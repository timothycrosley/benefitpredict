"""Automated batch triage for unreviewed retained MRF sources in review_backlog."""

import argparse
import csv
import gzip
import json
import re
import time
import zipfile
from compression import zstd
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from scripts.marketplace_discovery import DEST, open_db

NEGOTIATED_DOLLAR_RE = re.compile(
    rb'"negotiated_type"\s*:\s*"(?:negotiated|fee schedule)"', re.IGNORECASE
)
NON_DOLLAR_RE = re.compile(
    rb'"negotiated_type"\s*:\s*"(?:percentage|per diem|derived)"', re.IGNORECASE
)
PROFESSIONAL_RE = re.compile(rb'"billing_class"\s*:\s*"professional"', re.IGNORECASE)
INSTITUTIONAL_RE = re.compile(rb'"billing_class"\s*:\s*"institutional"', re.IGNORECASE)
TYPED_NPI_RE = re.compile(rb'"tin"\s*:\s*\{[^{}]*"type"\s*:\s*"npi"', re.IGNORECASE)
CPT_HCPCS_RE = re.compile(rb'"billing_code_type"\s*:\s*"(?:CPT|HCPCS)"', re.IGNORECASE)
OTHER_CODE_TYPE_RE = re.compile(
    rb'"billing_code_type"\s*:\s*"(MS-DRG|RC|NDC|CDT|ICD|LOCAL|APC|DRG|CSTM-ALL)"',
    re.IGNORECASE,
)
EXPIRATION_YEAR_RE = re.compile(rb'"expiration_date"\s*:\s*"(20\d\d)-')
RATE_VALUE_RE = re.compile(rb'"negotiated_rate"\s*:\s*([0-9]+(?:\.[0-9]+)?)')
PR_GROUP_ID_RE = re.compile(rb'"provider_group_id"\s*:\s*(\d+)')
RATE_REF_BLOCK_RE = re.compile(rb'"provider_references"\s*:\s*\[([0-9,\s]+)\]')


def sample_failure_pattern(path, max_bytes=262144):
    """Classify a retained MRF source using a bounded header/prefix sample."""
    start = time.monotonic()
    p = Path(path)
    try:
        with p.open("rb") as source:
            magic = source.read(4)
        if magic.startswith(b"PK"):
            # Never extract archives to disk. Ambiguous containers need member review.
            with zipfile.ZipFile(p) as archive:
                members = [m for m in archive.infolist() if not m.is_dir()]
                if len(members) != 1 or members[0].flag_bits & 1:
                    return "archive_needs_review", {}, time.monotonic() - start
                with archive.open(members[0]) as stream:
                    data = stream.read(max_bytes)
        else:
            reader = (
                gzip.open
                if magic.startswith(bytes.fromhex("1f8b"))
                else (zstd.open if magic == bytes.fromhex("28b52ffd") else open)
            )
            with reader(p, "rb") as stream:
                data = stream.read(max_bytes)
    except FileNotFoundError:
        return "missing_file", {}, time.monotonic() - start
    except (
        OSError,
        EOFError,
        ValueError,
        zipfile.BadZipFile,
        RuntimeError,
        zstd.ZstdError,
    ) as exc:
        return (
            "invalid_json_or_corrupt",
            {"error": str(exc)[:120]},
            time.monotonic() - start,
        )

    stripped = data.removeprefix(bytes.fromhex("efbbbf")).lstrip()
    if not stripped:
        return "empty_payload", {}, time.monotonic() - start
    if stripped[:1] == b"<" or b"<html" in stripped[:512].lower():
        return "html_instead_of_json", {}, time.monotonic() - start
    if stripped[:1] not in (b"{", b"["):
        return "invalid_json_or_corrupt", {}, time.monotonic() - start

    has_in_network = b'"in_network"' in data
    has_dollar = bool(NEGOTIATED_DOLLAR_RE.search(data))
    has_non_dollar = bool(NON_DOLLAR_RE.search(data))
    has_prof = bool(PROFESSIONAL_RE.search(data))
    has_inst = bool(INSTITUTIONAL_RE.search(data))
    has_typed_npi = bool(TYPED_NPI_RE.search(data))
    has_cpt = bool(CPT_HCPCS_RE.search(data))
    other_codes = sorted(
        {m.decode("ascii", "ignore").upper() for m in OTHER_CODE_TYPE_RE.findall(data)}
    )
    years = sorted({int(y) for y in EXPIRATION_YEAR_RE.findall(data)})
    rate_vals = [float(v) for v in RATE_VALUE_RE.findall(data)]
    has_zero_only = bool(rate_vals) and all(v == 0 for v in rate_vals)
    pr_header_ids = set(PR_GROUP_ID_RE.findall(data))
    rate_ref_ids = set()
    for block in RATE_REF_BLOCK_RE.findall(data):
        rate_ref_ids.update(re.findall(rb"\d+", block))
    broken_fk = (
        bool(pr_header_ids)
        and bool(rate_ref_ids)
        and b'"location"' not in data
        and not (pr_header_ids & rate_ref_ids)
    )
    details = {
        "has_in_network": has_in_network,
        "has_dollar": has_dollar,
        "has_non_dollar": has_non_dollar,
        "has_professional": has_prof,
        "has_institutional": has_inst,
        "has_typed_npi": has_typed_npi,
        "has_cpt_hcpcs": has_cpt,
        "has_zero_only": has_zero_only,
        "broken_provider_fk": broken_fk,
        "other_code_types": other_codes,
        "expiration_years": years,
    }

    if not has_in_network:
        pattern = "no_in_network_in_sample"
    elif broken_fk:
        pattern = "broken_provider_fk_in_sample"
    elif has_zero_only:
        pattern = "zero_dollar_rates_only"
    elif has_non_dollar and not has_dollar:
        pattern = "percentage_or_per_diem_only"
    elif has_inst and not has_prof:
        pattern = "institutional_only_in_sample"
    elif other_codes and not has_cpt:
        pattern = "non_standard_billing_code_type"
    elif years and max(years) < 2026:
        pattern = "expired_rates_in_sample"
    elif has_typed_npi:
        pattern = "typed_npi_roster_candidate"
    else:
        pattern = "needs_deep_scan"
    return pattern, details, time.monotonic() - start


def triage_backlog(db, limit=500, max_workers=6, out_dir=None):
    """Batch-probe unreviewed review_backlog sources and write ranked summaries."""
    db.executescript("""
        create table if not exists triage_probe(
            sha primary key,
            finding,
            pattern,
            details,
            seconds real,
            at
        );
    """)
    with db:
        db.execute("create table if not exists triage_migration(name text primary key)")
        if db.execute(
            "insert or ignore into triage_migration values('bom_v1')"
        ).rowcount:
            db.execute("""create table if not exists triage_prior_prefix as
                select * from triage_probe where pattern='invalid_json_or_corrupt' and details='{}'""")
            db.execute(
                "delete from triage_probe where sha in (select sha from triage_prior_prefix)"
            )
    has_repair = bool(
        db.execute(
            "select 1 from sqlite_master where type='table' and name='repair'"
        ).fetchone()
    )
    has_opportunity = bool(
        db.execute(
            "select 1 from sqlite_master where type='table' and name='opportunity'"
        ).fetchone()
    )
    repair_join = "left join repair rep using(sha)" if has_repair else ""
    repair_where = "and rep.sha is null" if has_repair else ""
    opp_join = "left join opportunity o using(sha)" if has_opportunity else ""
    opp_order = "coalesce(o.expected, 0) desc," if has_opportunity else ""

    jobs = db.execute(
        f"""select r.sha, r.finding, a.path
            from review r
            join asset a using(sha)
            {repair_join}
            {opp_join}
            left join triage_probe tp using(sha)
            where tp.sha is null
              and coalesce(r.finding, '') != 'price found'
              and a.path is not null
              and a.path != ''
              {repair_where}
            order by {opp_order} a.bytes desc, r.sha
            limit ?""",
        (limit,),
    ).fetchall()

    probed = 0
    if jobs:
        with ThreadPoolExecutor(max_workers=min(6, max(1, max_workers))) as pool:
            futures = {
                pool.submit(sample_failure_pattern, path): (sha, finding)
                for sha, finding, path in jobs
            }
            for future in as_completed(futures):
                sha, finding = futures[future]
                pattern, details, elapsed = future.result()
                db.execute(
                    "insert or replace into triage_probe values(?,?,?,?,?,datetime('now'))",
                    (
                        sha,
                        finding,
                        pattern,
                        json.dumps(details, sort_keys=True),
                        elapsed,
                    ),
                )
                probed += 1
                if probed % 100 == 0:
                    db.commit()
        db.commit()

    has_opp_now = bool(
        db.execute(
            "select 1 from sqlite_master where type='table' and name='opportunity'"
        ).fetchone()
    )
    if has_opp_now:
        summary_sql = """
            select tp.finding, tp.pattern,
                   count(*) as sources,
                   coalesce(sum(a.bytes), 0) as stored_bytes,
                   coalesce(sum(o.plans), 0) as plan_links,
                   coalesce(sum(o.offerings), 0) as offering_links,
                   round(coalesce(sum(o.expected), 0), 2) as weighted_gap
            from triage_probe tp
            left join asset a using(sha)
            left join opportunity o using(sha)
            group by tp.finding, tp.pattern
            order by weighted_gap desc, sources desc
        """
    else:
        summary_sql = """
            select tp.finding, tp.pattern,
                   count(*) as sources,
                   coalesce(sum(a.bytes), 0) as stored_bytes,
                   0 as plan_links,
                   0 as offering_links,
                   0.0 as weighted_gap
            from triage_probe tp
            left join asset a using(sha)
            group by tp.finding, tp.pattern
            order by sources desc
        """
    cur = db.execute(summary_sql)
    cols = [d[0] for d in cur.description]
    summary_rows = [dict(zip(cols, row)) for row in cur.fetchall()]

    target_dir = Path(out_dir) if out_dir else DEST
    if target_dir and target_dir.exists():
        csv_tmp = target_dir / "triage-summary.tmp"
        with csv_tmp.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=cols)
            writer.writeheader()
            writer.writerows(summary_rows)
        csv_tmp.replace(target_dir / "triage-summary.csv")

        json_tmp = target_dir / "triage.tmp"
        json_tmp.write_text(
            json.dumps(
                {
                    "newly_probed": probed,
                    "total_probed": db.execute(
                        "select count(*) from triage_probe"
                    ).fetchone()[0],
                    "summary": summary_rows,
                },
                indent=2,
            )
        )
        json_tmp.replace(target_dir / "triage.json")

    return {
        "newly_probed": probed,
        "total_probed": db.execute("select count(*) from triage_probe").fetchone()[0],
        "summary": summary_rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory-db", type=Path)
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    db_path = args.inventory_db or (DEST / "inventory.sqlite")
    from scripts.marketplace_discovery import REVIEW
    from scripts.wa_storage import data_directory, reservation

    if (
        not REVIEW
        or db_path != DEST / "inventory.sqlite"
        or args.out_dir not in (None, DEST)
    ):
        parser.error("Use BP_REVIEW on a fresh private fork")
    with reservation(1_000_000_000):
        data_directory(DEST)
        parent = json.loads((DEST / "parent.json").read_bytes())
        if (
            parent["generated_at"]
            != json.loads((DEST / "progress.json").read_bytes())["generated_at"]
        ):
            parser.error("Cannot modify completed review")
        from scripts.marketplace_resume import checkpoint

        db = open_db(db_path)
        if checkpoint(db, DEST)[0]["generated_at"] != parent["generated_at"]:
            db.close()
            parser.error("Use a fresh fork")
        try:
            result = triage_backlog(
                db,
                limit=args.limit,
                max_workers=args.workers,
                out_dir=args.out_dir or db_path.parent,
            )
            print(json.dumps(result, indent=2), flush=True)
        finally:
            db.close()


if __name__ == "__main__":
    main()

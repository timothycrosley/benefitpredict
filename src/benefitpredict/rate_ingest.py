"""Validated offline adapter for the production TiC-to-Parquet reader."""

import gzip
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import duckdb

from benefitpredict.rate_inputs import convert, members


def _combine(parts, dest, db):
    """Reserve disjoint intervals for each member, including negative inline IDs."""
    tables = {
        "rates": ("rate_group_id",),
        "providers": ("provider_group_id",),
        "rate_providers": ("rate_group_id", "provider_group_id"),
    }
    if len(parts) == 1:
        for table in tables:
            shutil.move(parts[0] / f"{table}.parquet", dest)
        return
    queries = {table: [] for table in tables}
    offset = 0
    for part in parts:
        files = {t: str(part / f"{t}.parquet").replace("'", "''") for t in tables}
        bounds = " union all ".join(
            f"select min({c}) lo,max({c}) hi from '{files[t]}'"
            for t, cols in tables.items()
            for c in cols
        )
        lo, hi = db.execute(f"select min(lo),max(hi) from ({bounds})").fetchone()
        if lo is None:
            continue
        for table, cols in tables.items():
            shift = ", ".join(f"{c} + ({offset - lo}) as {c}" for c in cols)
            queries[table].append(f"select * replace ({shift}) from '{files[table]}'")
        offset += hi - lo + 1
    for table, parts_sql in queries.items():
        db.execute(
            f"copy ({' union all '.join(parts_sql)}) to ? (format parquet, compression zstd)",
            [str(dest / f"{table}.parquet")],
        )


def ingest(
    path,
    out,
    binary,
    *,
    options=(),
    rosters=None,
    refresh=False,
    standard=False,
    unsigned_ids=False,
):
    """Prepare each archive member independently. Publish a cache only on success."""
    out = Path(out)
    if out.exists() and not refresh:
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        tmp = Path(tmp)
        dest = tmp / "result"
        dest.mkdir()
        parts, dates, checks = [], [], []
        rows = 0
        totals = {
            "items_processed": 0,
            "provider_rows": 0,
            "rate_provider_rows": 0,
            "elapsed_seconds": 0.0,
        }

        def parse(source, folder, extra=()):
            subprocess.run(
                [
                    str(binary),
                    "--input",
                    str(source),
                    "--out-dir",
                    str(folder),
                    *options,
                    *extra,
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE if extra else None,
            )

        def prepared():
            if standard and not unsigned_ids and Path(path).suffix in {".gz", ".zst"}:
                # The opt-in reader validates the entire compressed document,
                # including skipped values and EOF, before the direct parse.
                folder = tmp / "standard"
                try:
                    parse(path, folder, ("--standard",))
                except subprocess.CalledProcessError as exc:
                    if exc.returncode < 0:
                        raise
                    # Noncanonical fields, repaired headers and external groups
                    # must go through the full conversion path below.
                    if folder.exists():
                        shutil.rmtree(folder)
                else:
                    checks.append(
                        {
                            "price": True,
                            "repaired": False,
                            "missing_rosters": 0,
                            "network": True,
                            "standard": True,
                        }
                    )
                    yield folder
                    return
            for index, stream in enumerate(members(path)):
                canonical = tmp / "rates.json.gz"
                with gzip.open(canonical, "wb", compresslevel=1) as writer:
                    report = convert(stream, writer, rosters, unsigned_ids=unsigned_ids)
                checks.append(report)
                if report["price"]:
                    folder = tmp / str(index)
                    parse(canonical, folder)
                    yield folder

        for folder in prepared():
            meta = json.loads((folder / "meta.json").read_bytes())
            if meta.get("last_updated_on"):
                dates.append(meta["last_updated_on"])
            for key in totals:
                totals[key] += meta[key]
            rows += meta["rate_rows"]
            parts.append(folder)
        if not parts or not rows:
            raise ValueError("No usable rate data")
        with duckdb.connect(
            config={
                "temp_directory": str(tmp / "spill"),
                "threads": 2,
                "memory_limit": "3GB",
                "max_temp_directory_size": "10GB",
            }
        ) as db:
            _combine(parts, dest, db)
            # A single positive witness suffices. Bound the hash build for
            # very large schedules before attempting the exhaustive join.
            eligible = """
                select rate_group_id from read_parquet(?)
                where negotiated_rate>=0.20 and isfinite(negotiated_rate)
                and not regexp_matches(upper(trim(negotiated_type)), 'PERCENT|DIEM|^%$|^CAPITATION$')
                and ((upper(billing_code_type) in ('CPT','HCPCS','CPT/HCPCS','HCPCS/CPT')
                     and regexp_full_match(upper(billing_code),'[0-9]{5}|[A-CE-Z][0-9]{4}|[0-9]{4}[FTUM]')
                     and billing_code!='00000')
                  or (upper(billing_code_type) in ('MS-DRG','MSDRG')
                     and regexp_full_match(billing_code,'[0-9]{3}') and billing_code!='000'))
            """
            paths = [
                str(dest / f"{t}.parquet")
                for t in ("rates", "rate_providers", "providers")
            ]
            matched = db.execute(
                f"""
                with sample_rates as materialized ({eligible} limit 1024),
                sample_links as materialized (
                    select provider_group_id from read_parquet(?)
                    semi join sample_rates using(rate_group_id) limit 4096
                )
                select 1 from read_parquet(?) semi join sample_links using(provider_group_id)
                where regexp_full_match(npi,'[12][0-9]{{9}}') limit 1
                """,
                paths,
            ).fetchone()
            if not matched:
                matched = db.execute(
                    f"""
                    select 1 from ({eligible}) r
                    join read_parquet(?) using(rate_group_id)
                    join read_parquet(?) using(provider_group_id)
                    where regexp_full_match(npi,'[12][0-9]{{9}}') limit 1
                    """,
                    paths,
                ).fetchone()
            if not matched:
                raise ValueError("No provider-linked medical rate after filtering")
        meta = dict(
            last_updated_on=max(dates, default=None),
            rate_rows=rows,
            checks=checks,
            **totals,
        )
        (dest / "meta.json").write_text(json.dumps(meta))
        if refresh and out.exists():
            # Preserve unrelated cache entries. Only replace completed tables.
            for name in (
                "providers.parquet",
                "rate_providers.parquet",
                "rates.parquet",
                "meta.json",
            ):
                (dest / name).replace(out / name)
        else:
            dest.rename(out)
        return meta

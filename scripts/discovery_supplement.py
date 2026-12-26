"""Publish nothing. Build a private additive overlay for existing live county plans."""

import argparse
import gzip
import json
import os
import re
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from scripts.discovery_release import (
    LIVE,
    catalog_rows,
    checked,
    digest,
    encode,
    require,
)
from scripts.wa_scan import Scan
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "staging/national-coverage"
DB = BASE / "review-2x9q203f/inventory.sqlite"
AGES = ["0-14", *map(str, range(15, 64)), "64+"]
TIERS = ["individual", "couple", "parent", "family"]
PUBLIC = "https://"


def url(s):
    if not s or not s.startswith(PUBLIC) or any(ord(c) < 33 for c in s) or "\\" in s:
        return None
    u = urlsplit(s)
    if not u.hostname or u.username or u.password or u.query or "@" in s:
        return None
    return s if not u.fragment or re.fullmatch("page=[0-9]+", u.fragment) else None


def available(index, st):
    entry = index["states"][st]
    path = ROOT / "staging" / index["catalog"].removeprefix("releases/")
    meta = json.loads(checked(path, index["catalog_sha256"]))["states"][st]
    require(
        entry["catalog"] == f"releases/{path.parent.name}/{st}/catalog.json.gz",
        "catalog path",
    )
    obj = json.loads(
        gzip.decompress(
            checked(
                path.parent / st / "catalog.json.gz", meta["sha256"]["catalog.json.gz"]
            )
        )
    )
    require(obj["state"] == st, "state")
    return {
        (county, plan): (str(region), p)
        for (_, year, plan, county), (_, _, region, p) in catalog_rows(obj)
        if year == 2027
    }


def packages(db):
    for key, kind in [("premium_libraries", "individual"), ("supplements", "family")]:
        [folders] = db.execute(
            "select version from imported where name=?", [key]
        ).fetchone()
        for name in json.loads(folders):
            path = Path(name)
            require(path.resolve().parent == BASE, "Unexpected library path")
            for manifest in sorted(
                path.glob("*/manifest.json")
                if (path / "summary.json").exists()
                else [path / "manifest.json"]
            ):
                meta = json.loads(manifest.read_bytes())
                for st, pin in meta.get(kind, {}).items():
                    if st in {"WA", "NM", "IL", "CT"}:
                        continue
                    table = (
                        "premium_library" if kind == "individual" else "family_schedule"
                    )
                    refs = db.execute(
                        f"select distinct manifest from {table} where state=?", [st]
                    ).fetchall()
                    if not refs:
                        continue
                    require(
                        refs == [(digest(manifest.read_bytes()),)] and meta["private"],
                        "unreviewed package " + st,
                    )
                    data = manifest.parent / st / (kind + ".parquet")
                    checked(data, pin)
                    yield st, (kind, data, refs[0][0], meta)


def schedules(conn, st, spec):
    kind, path, pin, meta = spec
    age = kind == "individual"
    groups = AGES if age else TIERS
    key = "age_band" if age else "tier"
    conn.read_parquet(str(path)).create_view("src", replace=True)
    fields = {v[0] for v in conn.execute("describe src").fetchall()}
    require(
        not conn.execute(
            "select 1 from src where state is distinct from ? or year is distinct from 2027 limit 1",
            [st],
        ).fetchone(),
        "wrong cohort",
    )
    terms = {}
    if "standard_terms" in fields:
        for county, plan, body in conn.execute(
            "select distinct county,plan_id,standard_terms from src"
        ).fetchall():
            require(
                terms.setdefault((county, plan), body) == body,
                "mixed benefit terms " + plan,
            )
    extras = [
        k
        for k in (
            "original_id",
            "federal_area_conflict",
            "exhibit_rate_conflict",
            "dependent_limit",
            "zip_restrictions",
            "tobacco_source_sha",
            "source_pages",
            "source_page",
            "source_basis",
            "cms_status",
        )
        if k in fields
    ]
    cols = ["county", "plan_id", "area", "source_sha", "source_url", *extras]
    q = (
        f"select {','.join(cols)},list({key}),list(monthly_cents)"
        + (",list(tobacco_monthly_cents)" if age else "")
        + " from src group by all order by county,plan_id"
    )
    seen = set()
    for items in conn.execute(q).fetchall():
        c, p, area, sha, source = items[:5]
        other = dict(zip(extras, items[5 : len(cols)], strict=True))
        row = items[len(cols) :]
        bands = row[0]
        require(
            (c, p) not in seen
            and sorted(bands) == sorted(groups)
            and len(sha) == 64
            and area,
            "mixed or missing schedule " + p,
        )
        seen.add((c, p))
        prov = {"manifest_sha256": pin, "source_sha256": sha}
        if url(source):
            prov["source"] = source
        for k in [
            "source_page",
            "source_pages",
            "source_basis",
            "cms_status",
            "tobacco_source_sha",
        ]:
            if other.get(k):
                prov[k] = other[k]
        cents = [row[1][bands.index(b)] for b in groups]
        require(all(type(a) is int and a > 0 for a in cents), "invalid premium")
        record = {
            "canonical_plan": p,
            "provenance": prov,
            "area": str(area),
            "currency": "USD",
        }
        if age:
            tobacco = [row[2][bands.index(b)] for b in groups]
            require(
                all(
                    type(a) is int and a >= v
                    for a, v in zip(tobacco, cents, strict=True)
                ),
                "invalid tobacco",
            )
            record.update(
                age_bands=AGES, monthly_cents=cents, tobacco_monthly_cents=tobacco
            )
        else:
            require(meta["tiers"] == TIERS, "tier order")
            record.update(monthly_cents=dict(zip(groups, cents, strict=True)))
            if other.get("dependent_limit"):
                record["dependent_limit"] = other["dependent_limit"]
        yield c, p, other, record, terms.get((c, p))


def benefits(raw, p, pin):
    a = json.loads(raw)
    require(a["id"] in (p, p + "-01"), "wrong variant")
    base = {
        "canonical_plan": p,
        "provenance": {"manifest_sha256": pin, "terms_sha256": digest(raw.encode())},
    }
    if a["id"] != p:
        base["variant"] = a["id"]
    links = {
        k: url(a.get(v))
        for k, v in [
            ("sbc", "source"),
            ("directory", "directory"),
            ("formulary", "formulary"),
        ]
        if url(a.get(v))
    }
    if links and base.get("variant"):
        yield "plan_references", {**base, **links}
    if a.get("benefits") and a.get("ded") and a.get("max"):
        if url(a.get("source")):
            base = {**base, "provenance": {**base["provenance"], "source": a["source"]}}
        yield (
            "standard_benefits",
            {
                **base,
                "ded": a["ded"],
                "max": a["max"],
                "benefits": a["benefits"],
                "limits": a.get("limits") or {},
                "scope": "Published standard design only. Check the plan document for exceptions and cost-sharing reductions.",
            },
        )


def pharmacy(a):
    p = a["variant"].removesuffix("-01")
    require(p + "-01" == a["variant"], "tier variant")
    prov = {"source_sha256": a["sha"], "updated": a["updated"]}
    if url(a["source"]):
        prov["source"] = a["source"]
    for k in ("member_page_sha", "member_page_bounded", "captured", "older_record"):
        if k in a:
            prov[k] = a[k]
    links = {
        k: a[k]
        for k in (
            "sbc",
            "formulary",
            "issuer_rule",
            "january_reference",
            "update_reference",
        )
        if url(a.get(k))
    }
    return {
        "canonical_plan": p,
        "variant": a["variant"],
        "provenance": prov,
        **links,
        "tiers": a["tiers"],
        "labels": a["labels"],
        "scope": "Standard plan tier labels only. Verify individual drugs, restrictions and current coverage.",
    }


def same_zips(before, after):
    if not before and not after:
        return True
    if not before or not after or not re.fullmatch(r"[0-9, ]+", after):
        return False
    return sorted(before) == sorted(re.split(r"[, ]+", after.strip()))


def consistent(band, record):
    cents = record["monthly_cents"]
    if isinstance(cents, dict):
        a, b, c, d = [cents[k] for k in TIERS]
        cents = [a, b, c, c, c, d, d, d]
    return (
        bool(band)
        and len(band) == len(cents)
        and all(a is None or a == b for a, b in zip(band, cents, strict=True))
    )


def export_state(st, spec, live, db, conn, scan, folder, files, holds):
    out = folder / st
    out.mkdir()
    county_rows = defaultdict(dict)
    stats = Counter()

    def put(c, p, kind, details):
        key = p, kind
        require(key not in county_rows[c] and (c, p) in live, "duplicate or orphan")
        if live[c, p][1].get("zips"):
            details = {**details, "zips": live[c, p][1]["zips"]}
        record = {"plan_id": p, "kind": kind, "details": details}
        try:
            scan.walk(record)
        except ValueError:
            holds.append([st, c, p, kind, "wording review"])
            return
        county_rows[c][key] = record
        stats[kind] += 1

    aliases = {
        (c, p): src
        for c, p, src in db.execute(
            "select county,plan,original from identity_change where state=?", [st]
        )
    }
    if spec:
        age = spec[0] == "individual"
        table = "premium_library" if age else "family_schedule"
        expected = {
            (c, p): v
            for c, p, v in db.execute(
                f"select county,plan,{'source_sha' if age else 'original'} from {table} where state=?",
                [st],
            )
        }
        for c, p, other, row, raw in schedules(conn, st, spec):
            original = other.get("original_id") or aliases.get((c, p), p)
            require(
                expected.pop((c, p))
                == (row["provenance"]["source_sha256"] if age else original),
                "unreviewed row",
            )
            kind = "age_schedule" if age else "household_schedule"
            if (
                (c, original) not in live
                or other.get("federal_area_conflict")
                or other.get("exhibit_rate_conflict")
            ):
                holds.append(
                    [
                        st,
                        c,
                        p,
                        kind,
                        "outside baseline"
                        if (c, original) not in live
                        else "source conflict",
                    ]
                )
                continue
            region, prior = live[c, original]
            if not same_zips(prior.get("zips"), other.get("zip_restrictions")):
                holds.append([st, c, p, kind, "ZIP review"])
                continue
            if consistent(prior["rates"].get(region), row):
                put(c, original, kind, row)
            else:
                holds.append([st, c, p, kind, "premium mismatch"])
            if raw:
                for k, details in benefits(raw, p, spec[2]):
                    put(c, original, k, details)
        require(not expected, "missing schedules")
    for variant, payload in db.execute(
        "select variant,payload from pharmacy_design where substr(variant,6,2)=?", [st]
    ):
        a = json.loads(payload)
        require(variant == a["variant"], "different variant")
        row = pharmacy(a)
        p = row["canonical_plan"]
        for c in a["counties"]:
            if (c, p) in live:
                put(c, p, "pharmacy_tiers", row)
            else:
                holds.append([st, c, p, "pharmacy_tiers", "outside baseline"])
    if st == "CO":
        for p, payload in db.execute("select * from co_rmhp_design"):
            a = json.loads(payload)
            require(
                a["contract"] == p + "-01" and url(a["source"]),
                "unverified Colorado terms",
            )
            for c in a["counties"]:
                if (c, p) not in live:
                    holds.append([st, c, p, "standard_benefits", "outside baseline"])
                    continue
                put(
                    c,
                    p,
                    "standard_benefits",
                    {
                        "canonical_plan": p,
                        "variant": a["contract"],
                        "benefits": a["services"],
                        "scope": a["scope"],
                        "provenance": {
                            "source": a["source"],
                            "source_sha256": a["source_sha"],
                        },
                    },
                )
    if not stats:
        return None
    counties = {}
    data = out / "supplement.parquet"
    # One state at a time. Both consumer encodings use the same ordered rows.
    conn.execute(
        "create or replace temp table result(state varchar,year integer,county varchar,plan_id varchar,kind varchar,record_json varchar)"
    )
    columns = [[] for _ in range(6)]

    def flush():
        if columns[0]:
            conn.execute(
                "insert into result select unnest(?),unnest(?),unnest(?),unnest(?),unnest(?),unnest(?)",
                columns,
            )
            for col in columns:
                col.clear()

    for c in sorted(county_rows):
        records = [r for _, r in sorted(county_rows[c].items())]
        if not records:
            continue
        obj = {"state": st, "year": 2027, "county": c, "records": records}
        raw = gzip.compress(encode(obj), compresslevel=6, mtime=0)
        key = f"{st}/{c}.json.gz"
        (folder / key).write_bytes(raw)
        files[key] = digest(raw)
        counties[c] = {
            "path": key,
            "sha256": files[key],
            "bytes": len(raw),
            "rows": len(records),
        }
        for r in records:
            for col, value in zip(
                columns,
                (st, 2027, c, r["plan_id"], r["kind"], encode(r["details"]).decode()),
                strict=True,
            ):
                col.append(value)
            if len(columns[0]) >= 1000:
                flush()
    flush()
    conn.execute(
        "copy result to ? (format parquet,compression zstd,row_group_size 8192)",
        [str(data)],
    )
    conn.execute("drop table result")
    rel = f"{st}/supplement.parquet"
    files[rel] = digest(data.read_bytes())
    check = conn.execute(
        "select state,year,county,plan_id,kind,record_json from read_parquet(?)",
        [str(data)],
    )
    for c, info in counties.items():
        obj = json.loads(
            gzip.decompress(checked(folder / info["path"], info["sha256"]))
        )
        expected = [
            (st, 2027, c, r["plan_id"], r["kind"], encode(r["details"]).decode())
            for r in obj["records"]
        ]
        require(check.fetchmany(len(expected)) == expected, "export mismatch")
    require(not check.fetchone(), "extra rows")
    return {"parquet": rel, "counties": counties, "counts": dict(stats)}


def run(bundle, deny):
    os.umask(0o077)
    graph = json.loads(checked(bundle, LIVE))
    scan = Scan(set(json.loads(deny.read_bytes())) - {"gold", "lab"})
    wal = Path(str(DB) + "-wal")
    require(not wal.exists() or not wal.stat().st_size, "Pending WAL")
    with (
        closing(sqlite3.connect(DB.as_uri() + "?mode=ro&immutable=1", uri=True)) as db,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "350MB",
                "temp_directory": "",
                "preserve_insertion_order": True,
            }
        ) as conn,
    ):
        specs = list(packages(db))
        require(len(dict(specs)) == len(specs), "multiple libraries")
        states = {}
        files = {}
        holds = []
        with reservation(650000000) as root:
            folder = Path(
                tempfile.mkdtemp(
                    prefix="supplement-",
                    dir=data_directory(root / "staging/national-discovery"),
                )
            )
        print(folder, flush=True)
        selected = dict(specs)
        for st in sorted(
            set(selected)
            | {"CO"}
            | {
                r[0]
                for r in db.execute(
                    "select distinct substr(variant,6,2) from pharmacy_design"
                )
            }
        ):
            if st == "WA":
                continue
            live = available(graph, st)
            with reservation(650000000):
                meta = export_state(
                    st, selected.get(st), live, db, conn, scan, folder, files, holds
                )
            if meta:
                states[st] = meta
            print(st, meta and meta["counts"], len(holds), flush=True)
            del live
        size = sum((folder / k).stat().st_size for k in files)
        require(size < 499000000, "budget")
        with reservation(10000000):
            review = Path(
                tempfile.mkdtemp(
                    prefix="supplement-review-",
                    dir=data_directory(
                        root / "reports/national-coordination/discovery"
                    ),
                )
            )
            (review / "holds.json").write_bytes(encode(holds))
            manifest = encode(
                {"states": states, "files": files, "parent": LIVE, "year": 2027}
            )
            (folder / "manifest.json").write_bytes(manifest)
            print(folder, digest(manifest), size, review, Counter(x[-1] for x in holds))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("deny", type=Path)
    args = parser.parse_args()
    run(args.bundle, args.deny)

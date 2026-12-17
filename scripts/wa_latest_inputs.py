"""Build every-code inputs for the Washington release from the WA pilot output.

The release builder (scripts/wa_simple.py) reads its "catalog" networks from
cut-down caches limited to the website's service list. This replaces them with
every code from the same source files:

  ambetter, ambetter-select, kaiser_nw  re-read from the local archive with the
                                        provider network filter the release uses
  molina, uhc, chpw                     the WA pilot's Parquet for the release's
                                        own source files
  lifewise-alpine                       LifeWise's file. LifeWise's index points
                                        both networks to it and the file does not
                                        tag providers by network, so provider
                                        scope is unverified.

Each network gets the exact source files the pinned catalog lists for it and
nothing else (no other states' networks, BlueCard, pharmacy, vision or
telehealth files). Every source is checked by sha256 against the catalog.

Output: <BP_WA_LATEST>/cache/kc_<network>/{providers,rates,rate_providers}.parquet
and meta.json, plus inputs.json describing each source. Run from the repository
root: .venv/bin/python -B -m scripts.wa_latest_inputs
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts import wa_lookup as wa

LATEST = Path(os.environ.get("BP_WA_LATEST", "/mnt/benefitpredict/staging/wa-latest"))
CACHE = LATEST / "cache"
PILOT = Path("/mnt/benefitpredict/cloud/wa-pilot")
ARCHIVE_DB = "/mnt/benefitpredict/archive/catalog.sqlite"
INGEST = Path("ingest/target/release/benefitpredict-ingest")
# Networks whose files mix several networks: keep provider groups tagged with this one.
FILTERS = {
    "ambetter": "Exchange WA",
    "ambetter-select": "Washington Cascade Care Select",
    "kaiser_nw": "KPNW NETWORK",
}
FROM_PILOT = ["molina", "uhc", "chpw"]
SHARED = {"lifewise-alpine": "lifewise"}
SHARED_NOTE = "shares the LifeWise file; provider scope unverified"


def catalog_sources():
    """Map each network to the (file name, sha256, url) the pinned catalog lists."""
    a = json.loads(ZipFile(wa.CAT).read("benefitpredict_data_wa/index.json"))
    out = {}
    for s in a["sources"].values():
        if s.get("scope") != "medical":
            continue
        routes = s["routes"] if isinstance(s["routes"], list) else eval(s["routes"])  # noqa: S307 (catalog literal)
        for r in routes:
            out.setdefault(r, {})[s["url"].split("?")[0].rsplit("/", 1)[-1]] = (s["sha256"], s["url"])
    return out


def pilot_manifests():
    by_sha = {}
    for f in (PILOT / "manifest").glob("*.json"):
        m = json.loads(f.read_bytes())
        (d,) = PILOT.glob(f"out/*/*/{m['key']}")
        by_sha[m["sha256"]] = (m, d)
    return by_sha


def plain(path, tmp):
    """The archive stores plain JSON as .json.zst, which the ingest tool can't read."""
    if not path.endswith(".zst"):
        return path
    sys.path.insert(0, "build/archive")
    sys.path.insert(0, "build/fast-stream")
    from catalog import open_blob

    out = tmp / Path(path).name.removesuffix(".zst")
    if not out.exists():
        with open_blob(path) as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 22)
    return str(out)


def merge(parts, out, db):
    """Concatenate ingest outputs, keeping each file's ids apart."""
    out.mkdir(parents=True, exist_ok=True)
    shift = 1 << 32
    for table, cols in (
        ("providers", "provider_group_id + {o} AS provider_group_id"),
        ("rate_providers", "rate_group_id + {o} AS rate_group_id, provider_group_id + {o} AS provider_group_id"),
        ("rates", "rate_group_id + {o} AS rate_group_id"),
    ):
        union = " UNION ALL ".join(
            f"SELECT * REPLACE ({cols.format(o=i * shift)}) FROM '{p}/{table}.parquet'" for i, p in enumerate(parts)
        )
        db.execute(f"COPY ({union}) TO '{out}/{table}.parquet' (FORMAT parquet, COMPRESSION zstd)")


def main():
    if CACHE.exists():
        sys.exit(f"{CACHE} exists; move it aside first")
    sources = catalog_sources()
    pilot = pilot_manifests()
    adb = duckdb.connect()
    adb.execute("install sqlite; load sqlite")
    adb.execute(f"attach '{ARCHIVE_DB}' as cat (type sqlite, read_only)")
    db = duckdb.connect(config={"threads": 12, "memory_limit": "40GB"})
    record = {}
    tmp = Path(tempfile.mkdtemp(prefix="wa-latest-", dir=LATEST))
    try:
        for net in [*FILTERS, *FROM_PILOT, *SHARED]:
            src_net = SHARED.get(net, net)
            files = sources[src_net]
            out = CACHE / ("kc_" + net)
            dates, rows = set(), 0
            if net in FILTERS:
                ((name, (sha, url)),) = files.items()
                (path,) = adb.execute("select path from cat.blobs where sha256=?", [sha]).fetchone()
                path = plain(path, tmp)
                p = subprocess.run(
                    [str(INGEST), "--input", path, "--out-dir", str(out),
                     "--expected-network", FILTERS[net], "--filter-network"],
                    capture_output=True, text=True, check=True,
                )
                meta = json.loads(p.stdout.strip().splitlines()[-1])
                dates.add(meta.get("last_updated_on") or None)
                rows = meta["rate_rows"]
            else:
                parts = []
                for name, (sha, url) in sorted(files.items()):
                    if sha not in pilot:
                        raise ValueError(f"{net}: {name} is not in the pilot output")
                    m, d = pilot[sha]
                    parts.append(d)
                    dates.add(m["ingest"].get("last_updated_on") or None)
                    rows += m["ingest"]["rate_rows"]
                if len(parts) == 1:
                    out.mkdir(parents=True)
                    for t in ("providers", "rates", "rate_providers"):
                        shutil.copyfile(parts[0] / f"{t}.parquet", out / f"{t}.parquet")
                else:
                    merge(parts, out, db)
            known = sorted(d for d in dates if d)
            meta = {"last_updated_on": known[-1] if known else None, "rate_rows": rows,
                    "files": len(files), "source_network": src_net}
            if net in FILTERS:
                meta["provider_filter"] = FILTERS[net]
            if net in SHARED:
                meta["note"] = SHARED_NOTE
            (out / "meta.json").write_text(json.dumps(meta, indent=1))
            counts = db.execute(
                f"select (select count(*) from '{out}/rates.parquet'),(select count(distinct npi) from '{out}/providers.parquet')"
            ).fetchone()
            record[net] = {**meta, "parquet_rate_rows": counts[0], "npis": counts[1],
                           "sources": {n: s for n, (s, _) in sorted(files.items())}}
            print(net, json.dumps({k: v for k, v in record[net].items() if k != "sources"}), flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    (LATEST / "inputs.json").write_text(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()

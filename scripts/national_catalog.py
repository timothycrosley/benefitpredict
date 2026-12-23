"""Build state catalogs from the site's county data. No price or network inference."""

import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import duckdb

from scripts.national_batch import read
from scripts.wa_scan import Scan
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = Path("site/us/data")
VERSION = "marketplace-2026.12.20.1"
DEST = ROOT / "staging" / VERSION


def encode(v):
    return json.dumps(
        v, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def check_plan(p):
    if not p["id"] or not p["issuer"] or not p["name"]:
        raise ValueError("Missing plan identity")
    for band in p["rates"].values():
        if len(band) not in (51, 8) or any(
            x is not None and (type(x) is not int or x < 0) for x in band
        ):
            raise ValueError(f"Unexpected premium band for {p['id']}")


def catalog(state, base_year, scan):
    counties = json.loads((BASE / f"{state}.json").read_bytes())
    tables = {}
    for fips, (county, region, key) in counties.items():
        if not re.fullmatch(r"[0-9]{5}", fips):
            raise ValueError(fips)
        paths = [(base_year, BASE / state / f"{key}.json")]
        if (BASE / (state + "27")).is_dir():
            paths.append((2027, BASE / (state + "27") / f"{fips}.json"))
        for year, path in paths:
            if path in tables:
                continue
            obj = json.loads(path.read_bytes())
            if obj["year"] != year:
                raise ValueError(path)
            for plan in obj["plans"]:
                check_plan(plan)
            scan.walk(obj)
            tables[path] = obj
    scan.walk(counties)
    return {
        "state": state,
        "base_year": base_year,
        "counties": counties,
        "catalogs": {str(p.relative_to(BASE))[:-5]: obj for p, obj in tables.items()},
    }


def build(db, state, year, scan, dest):
    obj = catalog(state, year, scan)
    src = dest / "rows.jsonl"
    with src.open("wb") as f:
        for key, data in obj["catalogs"].items():
            for pos, plan in enumerate(data["plans"]):
                f.write(
                    encode(
                        {
                            "catalog": key,
                            "ordinal": pos,
                            "year": data["year"],
                            "plan_id": plan["id"],
                            "plan_json": encode(plan).decode(),
                        }
                    )
                    + b"\n"
                )
    out = dest / state
    out.mkdir(exist_ok=True)
    parquet = out / "catalog.parquet"
    db.execute(
        """copy (select * from read_json(?, format='newline_delimited',
        columns={catalog:'VARCHAR', ordinal:'INTEGER', year:'INTEGER',
                 plan_id:'VARCHAR', plan_json:'VARCHAR'}) order by catalog, ordinal)
        to ? (format parquet, compression zstd)""",
        [str(src), str(parquet)],
    )
    index = {
        **obj,
        "catalogs": {
            k: {a: b for a, b in v.items() if a != "plans"}
            for k, v in obj["catalogs"].items()
        },
    }
    (out / "counties.json").write_bytes(encode(index))
    payload = json.loads((out / "counties.json").read_bytes())
    for data in payload["catalogs"].values():
        data["plans"] = []
    ids = set()
    for k, pos, y, pid, raw in db.execute(
        "select * from read_parquet(?) order by catalog, ordinal", [str(parquet)]
    ).fetchall():
        data = payload["catalogs"][k]
        p = json.loads(raw)
        if pos != len(data["plans"]) or y != data["year"] or pid != p["id"]:
            raise ValueError(k)
        data["plans"].append(p)
        ids.add((y, pid))
    body = gzip.compress(encode(payload), compresslevel=6, mtime=0)
    if json.loads(gzip.decompress(body)) != obj:
        raise ValueError(state)
    (out / "catalog.json.gz").write_bytes(body)
    return {
        "counties": len(obj["counties"]),
        "plans": len(ids),
        "years": sorted({y for y, _ in ids}),
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.iterdir())
        },
    }


def main():
    with reservation(10_000_000_000, packaging=True):
        data_directory(DEST)
        states = json.loads((BASE / "states.json").read_bytes())
        priority = Counter()
        for row in read("parity20/filings-2027"):
            priority[row["state"]] += int(row["projected_member_months"])
        if set(priority) != set(states):
            raise ValueError("Unexpected state inventory")
        scan = Scan(
            set(json.loads(Path("build/hf-wa/deny.json").read_bytes()))
            - {"gold", "lab"}
        )
        report = {}
        with duckdb.connect(
            config={"threads": 2, "temp_directory": str(DEST / "spill")}
        ) as db:
            for state, _ in priority.most_common():
                if state == "WA":
                    continue  # Separate released Washington dataset
                report[state] = build(db, state, states[state][1], scan, DEST)
                print(state, report[state]["plans"], flush=True)
        (DEST / "index.json").write_bytes(
            encode({"version": VERSION, "states": report})
        )


if __name__ == "__main__":
    main()

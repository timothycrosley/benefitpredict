"""Independent parity check of staged county and library listing additions."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

import duckdb

from scripts.discovery_release import LIVE, checked, digest, require

MANIFEST = "10c0ac672fc5075f3dfba5d64302ebccc1c6e5b84b1279dadf94f5a2bb7ae336"
UNITS = "449ace3248c81205ee8a4fa9c52c03e54102598f9ee14652ed82c2b182bb21f1"


def compare(folder, units):
    manifest = json.loads(checked(folder / "manifest.json", MANIFEST))
    require(manifest["bundle"] == LIVE and manifest["year"] == 2027, "baseline")
    web = {}
    for st, meta in manifest["states"].items():
        for c, pin in meta["counties"].items():
            path = f"{st}/{c}.json.gz"
            require(
                pin["path"] == path and manifest["files"][path] == pin["sha256"], path
            )
            raw = checked(folder / path, pin["sha256"])
            obj = json.loads(gzip.decompress(raw))
            require(
                len(raw) == pin["bytes"]
                and len(obj["plans"]) == pin["rows"]
                and (obj["state"], obj["year"], obj["county"]) == (st, 2027, c),
                path,
            )
            for plan in obj["plans"]:
                k = st, c, plan["plan_id"]
                require(k not in web, k)
                web[k] = plan
    matched = Counter()
    issues = []
    for line in gzip.decompress(checked(units, UNITS)).splitlines():
        r = json.loads(line)
        metric = r["metric"]
        if metric not in {
            "2027_listing",
            "official_benefit_link",
            "official_age_schedule",
        }:
            continue
        k = r["state"], r["county"], r["plan"]
        plan = web.get(k)
        if (
            not plan
            or r["live"]
            or r["year"] != 2027
            or plan["source_sha"] != r["source"]
            or plan["zip_status"] != r["zip_status"]
        ):
            issues.append([*k, metric, "identity or geography"])
        elif metric == "official_benefit_link" and not (
            plan["benefits"] or plan["benefit_summary"]
        ):
            issues.append([*k, metric, "missing benefits"])
        elif metric == "official_age_schedule" and not plan["premium"]:
            issues.append([*k, metric, "missing premium"])
        else:
            matched[metric] += 1
    count = len(web)
    require(count == 14807 and len(manifest["states"]) == 9, "catalog size")
    ny = [p for (st, _, _), p in web.items() if st == "NY"]
    require(len(ny) == 40, "MVP Secure additions")
    for p in ny:
        amounts = p["premium"]["monthly_cents"]
        require(
            p["plan_id"] == "56184NY0220002"
            and p["metal"] == "Catastrophic"
            and "special federal eligibility" in p["availability"]
            and isinstance(amounts, dict)
            and len(amounts) == 8
            and all(type(v) is int and v > 0 for v in amounts.values()),
            "NY display scope",
        )
    preferred = [
        p
        for (st, _, _), p in web.items()
        if st == "VA" and "preferred_network" in json.dumps(p["benefits"])
    ]
    require(
        len(preferred) == 1152
        and all(
            "preferred network" in json.dumps(p["benefit_summary"]).lower()
            for p in preferred
        ),
        "Virginia preferred network terms",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "200MB", "temp_directory": ""}
    ) as conn:
        for st, meta in manifest["states"].items():
            path = meta["parquet"]
            require(
                path == f"{st}/listings.parquet"
                and digest((folder / path).read_bytes()) == manifest["files"][path],
                path,
            )
            for state, year, c, p, carrier, name, metal, raw in conn.execute(
                "select state,year,county,plan_id,carrier,name,metal,plan_json from read_parquet(?)",
                [str(folder / path)],
            ).fetchall():
                plan = web.pop((state, c, p))
                require(
                    state == st
                    and year == 2027
                    and plan == json.loads(raw)
                    and [carrier, name, metal]
                    == [plan[x] for x in ["carrier", "name", "metal"]],
                    (st, c, p),
                )
    require(not web, "missing library entries")
    print(
        json.dumps(
            {
                "manifest": MANIFEST,
                "units": UNITS,
                "parity": count,
                "ny_household_schedules": len(ny),
                "va_preferred_network": len(preferred),
                "matched": matched,
                "exceptions": len(issues),
                "sample": issues[:5],
            },
            sort_keys=True,
        )
    )
    require(not issues, "review discrepancies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("units", type=Path)
    args = parser.parse_args()
    compare(args.folder, args.units)

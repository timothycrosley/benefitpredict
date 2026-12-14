"""Use Georgia Access's own plan-year public files, separately from historical CMS data."""

import argparse
import csv
import json
import re
import urllib.request
from pathlib import Path

if __package__:
    from .national import SITE, quality_ratings, read_plans, save
    from .national_kaiser_retail import apply_retail
else:
    from national import SITE, quality_ratings, read_plans, save
    from national_kaiser_retail import apply_retail

# Snapshot from https://georgiaaccess.gov/public-use-files/
BASE = "https://georgiaaccess.gov/wp-content/uploads/sites/4/2026/"
FILES = {
    "plan-attributes": "11/PLAN-PUF_20261106095934_2027.csv",
    "network": "11/NTWRK-PUF_20261001161630_2027.csv",
    "service-area": "11/SA-PUF_20261001161627_2027.csv",
    "benefits-and-cost-sharing": "10/BENCS-PUF_20261001161616_2027-1.csv",
    "quality": "11/QUAL-PUF_20261001161640_2027.csv",
    "rate": "11/RATE-PUF_20261001161618_2027.csv",
}


def apply_office_visits(plan):
    # 2027 Anthem 05S7, page 2. Both PCP tiers use the same three-visit
    # allowance. The combined PUF charge cannot be applied to every visit.
    if plan["id"] != "49046GA0700001":
        return
    if not plan["links"]["Summary of benefits"].endswith(
        "/05S7/English/DG166712061535.pdf"
    ) or plan["benefits"]["Primary care"] != "$40.00 + No Charge after deductible":
        raise ValueError("Review Anthem Georgia catastrophic office visits")
    plan["benefits"] = {**plan["benefits"], "Primary care": "No Charge after deductible"}
    plan["initialCopays"] = {"Primary care": [3, 40]}


def build(cache, out):
    folder = cache / "ga"
    folder.mkdir(exist_ok=True, parents=True)

    def files(kind, _):
        file = FILES[kind]
        path = folder / (file.split("/")[1].split("-")[0] + ".csv")
        if not path.exists():
            with urllib.request.urlopen(BASE + file, timeout=120) as response:
                path.write_bytes(response.read())
        with path.open(encoding="utf-8-sig", newline="") as src:
            reader = csv.reader(src)
            keys = [re.sub("[^a-z0-9]", "", k.lower()) for k in next(reader)]
            for values in reader:
                if not values:
                    continue
                if len(values) == len(keys) + 1 and values[-1] == "":
                    values.pop()
                row = dict(zip(keys, values, strict=True))
                if kind == "quality":
                    assert row["state"] == "GA"
                else:
                    assert row["businessyear"] == "2027" and row["statecode"] == "GA"
                yield row

    index = json.loads((SITE / "data/GA.json").read_bytes())
    areas = {f: r[1] for f, r in index.items()}
    ratings = quality_ratings(cache, (2027,))
    grouped = dict(read_plans(files, {}, {"GA": index}, areas, 2027, True, ratings, {}))
    assert grouped.keys() == index.keys()
    plans = {p["id"]: p for local in grouped.values() for p in local}
    for pid, plan in plans.items():
        if pid.startswith("89942GA"):
            apply_retail(folder, pid, "01", plan, plan["links"]["Summary of benefits"])
            for suffix, variant in plan.get("variants", {}).items():
                apply_retail(folder, pid, suffix, variant, variant["summary"])
    # Cross-check the national issuer/type score against the state's plan IDs.
    quality = {
        r["planid"]: int(r["overallratingvalue"])
        for r in files("quality", None)
        if r["overallratingvalue"] in set("12345")
    }
    assert all(p["rating"] == quality.get(pid) for pid, p in plans.items())
    print(len(plans), "plans,", sum(map(len, grouped.values())), "listings")
    for fips, local in grouped.items():
        for plan in local:
            apply_office_visits(plan)
            assert list(plan["rates"]) == [areas[fips]] and 0 < plan["ehb"] <= 1
            assert (
                plan["benefits"] and None not in plan["max"] and None not in plan["ded"]
            ), plan["id"]
        save(out / (fips + ".json"), {"year": 2027, "plans": local})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache, SITE / "data/GA27")

"""Offline Virginia geographic evidence dependencies. No offer promotion."""

import csv
import json
import re
from collections import Counter
from pathlib import Path

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_va_kp import CMS, SCC, pages
from scripts.discovery_va_sentara_consumer import AUDIT
from scripts.discovery_va_sentara_consumer import PINS as SENTARA
from scripts.discovery_va_tiered import APPROVAL, FOOTPRINT, HERE, PINS

FILINGS = FOOTPRINT.with_name("plans.parquet")
GUIDE = SCC.with_name("virginia-3f1926caea230fd1")
CHART = SCC.with_name("virginia-f1bb037ff9df1eb2")
SUMMARY = HERE / "summary.pdf"
VA = Path("site/us/premiums/VA2027.json")
CF = AUDIT.parent / "cf"
FIXED = {
    f: PINS[f]
    for f in [APPROVAL, FOOTPRINT, SCC, CMS / "plans.csv", CMS / "offerings.csv"]
}
FIXED.update(
    {
        AUDIT: SENTARA[AUDIT],
        SUMMARY: SENTARA[SUMMARY],
        FILINGS: "36822684b97e66d78e8dfdd52d6ac2a75c6734cb4eb79b69a04b6f242bcf9ec7",
        GUIDE: "d944fc39f2d12f16a87e02b791f9060f192cc3f789ebca4e373c92d3ddc18aa1",
        CHART: "8d6971b569a490a59e59845860d1fcec79541f08223e4c8bfa082ab3a1495b1c",
        VA: "76057f2efa8bc97f5e970a010d976410fcdc1fb83e84ca5617f378f6aa6bb310",
    }
)


def area(c, zips):
    if c in {"51013", "51510", "51600"}:
        require(not zips, "Unexpected partial area")
        return "issuer page and state name locality"
    if c in {"51107", "51610"}:
        return "state only, issuer page omits locality"
    require(c in {"51059", "51153"} and zips, "Unexpected scope")
    return "issuer page describes boundary, state lists ZIPs, address required"


def review():
    require(all(digest(p) == d for p, d in FIXED.items()), "Source drift")
    audit = json.loads(AUDIT.read_bytes())
    inputs = FIXED | {
        CF / f: audit["sources"]["carefirst"][f]["sha256"]
        for f in ["va.html", "plans.json"]
    }
    require(all(digest(p) == d for p, d in inputs.items()), "Issuer drift")
    page = " ".join(re.sub("<[^>]+>", "", (CF / "va.html").read_text()).split())
    require(
        "the cities of Alexandria and Fairfax, the town of Vienna, Arlington County and the areas of Fairfax and Prince William Counties in Virginia east of Route 123."
        in page,
        "Area text changed",
    )
    s = pages(SUMMARY)
    guide = pages(GUIDE)
    require(
        "1 additional non-Standard Gold plan, both on and off the exchange" in s[7]
        and "New plan option: BlueChoice HMO Gold 0" in guide[4]
        and "Gold 0 Med Ded 150 Drug Ded" in guide[28]
        and "No separate drug deductible" in pages(CHART)[1],
        "Gold review drift",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        footprints = {
            (i, c): z
            for i, c, z in db.execute(
                "select issuer,county,zip_limits from read_parquet(?)", [str(FOOTPRINT)]
            ).fetchall()
        }
        filings = {
            pid: (i, n, sub)
            for pid, i, n, sub in db.execute(
                "select plan_id,issuer,name,submission from read_parquet(?)",
                [str(FILINGS)],
            ).fetchall()
        }
    ids = set(audit["carefirst"])
    roster = [
        v
        for v in json.loads((CF / "plans.json").read_bytes())
        if v["plan_id"] in ids and 2027 in v["years"]
    ]
    require(
        len(roster) == len(ids) == 12 and {r["plan_id"] for r in roster} == ids,
        "Roster drift",
    )
    candidates = []
    for r in sorted(roster, key=lambda r: r["plan_id"]):
        pid = r["plan_id"]
        i, name, sub = filings[pid]
        info = audit["carefirst"][pid]
        require(
            name.startswith(r["marketing_name"].removesuffix("+"))
            and audit["issuers"][i]["areas"] == ["10"]
            and info["summary_url"] == r["summary_url"],
            "Plan mismatch",
        )
        for (issuer, c), z in sorted(footprints.items()):
            if issuer == i:
                candidates.append(
                    {
                        "plan": pid,
                        "name": name,
                        "issuer": i,
                        "filing": sub,
                        "serff": audit["issuers"][i]["serff"],
                        "network": info["network"],
                        "county": c,
                        "state_zip_limits": z,
                        "geography": area(c, z),
                        "oop_conflict": info["max_disagrees"],
                        "gold_drug_label_conflict": pid == "10207VA0380021",
                    }
                )
    require(
        len(candidates) == 84
        and sum(bool(r["state_zip_limits"]) for r in candidates) == 36,
        "Candidate count",
    )
    with (CMS / "plans.csv").open() as f:
        plans = {r["hios_id"]: r for r in csv.DictReader(f) if r["state"] == "VA"}
    require(
        not ids.intersection(plans)
        and set(plans) | ids == set(filings)
        and len(plans) == 73,
        "Plan controls",
    )
    counts = Counter()
    keys = set()
    with (CMS / "offerings.csv").open() as f:
        for row in csv.DictReader(f):
            if row["state"] != "VA":
                continue
            pid, c = row["hios_id"], row["county"]
            key = ("issuer", "network", "service_area")
            require(
                (pid, c) not in keys and all(row[k] == plans[pid][k] for k in key),
                "Area identity",
            )
            keys.add((pid, c))
            z = footprints[row["issuer"], c]
            require(
                z == row["zips"].split() and row["partial"] == str(int(bool(z))),
                "SCC footprint mismatch",
            )
            counts[(*[row[k] for k in key], bool(z))] += 1
    require(
        len(keys) == 4986 and sum(n for k, n in counts.items() if k[-1]) == 106,
        "Area controls",
    )
    return {
        "sha256": {str(f): d for f, d in inputs.items()},
        "issuer_candidates": candidates,
        "counts": {
            " ".join([i, n, a, "partial" if partial else "whole"]): v
            for (i, n, a, partial), v in sorted(counts.items())
        },
        "dependencies": "CMS plan, service area and partial flags. SCC assigns county ZIPs within CMS area multiset. CareFirst has no CMS area rows and uses issuer intent only. No plan eligibility established.",
    }


if __name__ == "__main__":
    (HERE / "dependencies.json").write_text(
        json.dumps(review(), indent=2, sort_keys=True) + "\n"
    )

"""Intersect named branches and CMS history with public Georgia plan areas."""

import csv
import json

from scripts.discovery_ga_home import PLAN, PUF
from scripts.discovery_ga_territory import OUT, digest, require

AREAS = PUF.with_name("service-area")
PINS = {
    AREAS: "f07312e1191dbd7b6d780690b1f61dd3ed25213835cf3a5277e149bfc2ce661e",
    OUT
    / "territory.json": "9baf6a54ecb2cdb4026ee93a8e88383c3211981995e15ac1506d927ba74bdba3",
}
# Only the counties in each branch's public list also represented by CMS ZIPs.
BRANCHES = {
    "117148": "13015 13055 13143 13213 13313",
    "117080": "13057 13117 13135",
    "117156": "13117 13139 13157 13311",
    "117318": "13145 13215",
    "117158": "13051 13103 13179 13191",
    "117123": "13107 13209 13267",
}


def intersect(site, area):
    if not site["business_name_match"] or site["other_directory_address"]:
        return {}
    counties = set(BRANCHES.get(site["ccn"], "").split()) & area
    return {
        c: sorted(k for k, v in site["single"].items() if c == v)
        for c in sorted(counties)
        if c in site["single"].values()
    }


def run():
    require(all(digest(p) == sha for p, sha in PINS.items()), "Source change")
    with AREAS.open(encoding="latin1") as f:
        area = {
            r["County"]
            for r in csv.DictReader(f)
            if r["StateCode"] == "GA"
            and r["BusinessYear"] == "2027"
            and r["IssuerId"] == "60224"
            and r["ServiceAreaId"] == "GAS001"
            and r["MarketCoverage"] == "Individual"
            and r["DentalOnlyPlan"] == "No"
            and r["PartialCounty"] == "No"
            and not r["ZipCodes"]
        }
    require(len(area) == 131, "Area change")
    rows = []
    for s in json.loads((OUT / "territory.json").read_bytes())["rows"]:
        for c, zips in intersect(s, area).items():
            rows.append(
                {
                    "ccn": s["ccn"],
                    "npi": s["npi"],
                    "county": c,
                    "zips": zips,
                    "historical_codes": s["consistent_codes"],
                }
            )
    return {
        "plan": PLAN,
        "variant": "03",
        "rows": rows,
        "limit": "Named agency reach and historical CMS ZIP observations intersect full plan counties. No direct prices, current enrollment or guaranteed coverage.",
    }


if __name__ == "__main__":
    data = run()
    p = OUT / "reach.json"
    with p.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2)
    print(
        digest(p),
        len(data["rows"]),
        len({x["county"] for x in data["rows"]}),
        len({z for x in data["rows"] for z in x["zips"]}),
    )

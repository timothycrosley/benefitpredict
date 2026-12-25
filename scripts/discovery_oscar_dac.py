"""Corroborate office billing names at preferred Oscar addresses. No county assignment."""

import csv
import json
import os
import re
from collections import defaultdict

from scripts.discovery_oscar import DIR
from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys

TERMS = "4d9c8afa03c4ae0c9138ab4635e4e36f92f2a45d5db98b2e00a053ccfdd9f020"
ROSTER = "af862cc3eb58dea0f3fc9c3094b1257adcac6ae7ad5dc4ca52b268363e8e60b5"
DAC = "826a13aa2eca15158802400415a22f30ce6e07cd66b6d6a3a1b60ee3d66794a2"
PRIMARY = {
    "Family Practice": "FAMILY PRACTICE",
    "Internal Medicine": "INTERNAL MEDICINE",
    "Nurse Practitioner": "NURSE PRACTITIONER",
    "Physician Assistant": "PHYSICIAN ASSISTANT",
    "General Practitioner": "GENERAL PRACTICE",
    "Pediatrician": "PEDIATRIC MEDICINE",
}


def norm(v):
    return re.sub("[^A-Z0-9]", "", v.upper())


def match(site, d):
    if d["suppressed_suite"] or not norm(d["business"]):
        return False
    if any(d[k] != site[k] for k in ("state", "npi", "postal")):
        return False
    return (
        norm(site["city"]) == norm(d["city"])
        and norm(site["suite"]) == norm(d["suite"])
        and bool(set(street_keys(site["street"])) & set(street_keys(d["street"])))
    )


def run():
    os.umask(0o077)
    dac = DIR.parent / "discovery-census/oscar_dac.json"
    require(
        digest(dac) == DAC
        and digest(DIR / "preferred.json") == ROSTER
        and digest(DIR / "terms.json") == TERMS,
        "Source drift",
    )
    roster = json.loads((DIR / "preferred.json").read_bytes())
    info = json.loads((DIR / "terms.json").read_bytes())
    by = defaultdict(list)
    for d in json.loads(dac.read_bytes())["rows"]:
        by[d["npi"]].append(d)
    rows = []
    for st, m in info["states"].items():
        path = DIR / (st + "_evidence.csv")
        require(digest(path) == m["evidence_hash"], "Changed terms")
        prices = defaultdict(list)
        with path.open() as f:
            for p in csv.DictReader(f):
                prices[p["npi"]].append(p)
        for s in roster["states"][st]["sites"]:
            require(
                s["as_of"] == "2026-12-19"
                and s["plans"] == sorted(m["plans"])
                and s["year"] == 2027
                and s["tier"] == "PREFERRED"
                and s["scope"] == "INDIVIDUAL",
                "Changed membership",
            )
            valid = [d for d in by[s["npi"]] if match(s, d)]
            if len({(norm(d["business"]), d["address_id"]) for d in valid}) != 1:
                continue
            for d in valid:
                for p in prices[s["npi"]]:
                    if p["postal"] != s["postal"] or norm(p["business"]) != norm(
                        d["business"]
                    ):
                        continue
                    confirmed = p["role"] == "primary" and any(
                        PRIMARY.get(k) == d["specialty"] for k in s["specialty"]
                    )
                    rows.append(
                        {
                            "site": s,
                            "term": p,
                            "dac_row": d["row"],
                            "specialty": d["specialty"],
                            "primary_confirmed": confirmed,
                            "single_tier_plans": [
                                pid
                                for pid, p1 in m["plans"].items()
                                if not p1["tiered"]
                            ],
                        }
                    )
    for st in info["states"]:
        for flag in [False, True]:
            subset = [
                r
                for r in rows
                if r["site"]["state"] == st and (not flag or r["primary_confirmed"])
            ]
            print(
                st,
                flag,
                len(subset),
                len({r["term"]["npi"] for r in subset}),
                len({r["term"]["billing_key"] for r in subset}),
            )
    report = {
        "checked": "2026-12-25",
        "dac": DAC,
        "roster": ROSTER,
        "terms": TERMS,
        "scope": "Candidate evidence only. Verify county, plan, and role before assignment. Preserve acceptance, setting and POS. Exclude tiered offerings.",
        "links": rows,
    }
    out = DIR / "dac.json"
    with out.open("x") as f:
        f.write(json.dumps(report, sort_keys=True) + "\n")
    print(digest(out))


if __name__ == "__main__":
    run()

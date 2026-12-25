"""Count conservative ND office price leads from the private streamed subset."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from scripts.discovery_ky import digest, require
from scripts.discovery_nd_terms import FIELDS, HEADER, REGISTRY_SHA


def rows(path):
    with gzip.open(path, "rt", newline="") as f:
        data = csv.DictReader(f)
        require(data.fieldnames == FIELDS, "Changed evidence columns")
        for row in data:
            require(
                "11" in row["pos"].split(",")
                and row["basis"] == "negotiated"
                and row["expiry"] >= "2027-01-01"
                and (
                    not row["modifier"]
                    or row["modifier"] == "AF"
                    and row["code"] in ("99204", "99214")
                    and row["role"] == "specialist"
                ),
                "Scope changed",
            )
            yield row


def key(r):
    return r["billing_key"], r["county"], r["code"], r["modifier"]


def summary(folder, accepted=None):
    roster = folder / "review.json"
    data = json.loads(roster.read_bytes())
    terms = json.loads((folder / "terms.json").read_bytes())
    path = folder / "evidence.csv.gz"
    require(
        terms["complete"]
        and terms["registry"] == REGISTRY_SHA
        and terms["route"] == digest(roster),
        "Incomplete pass",
    )
    expected = Counter()
    for i, part in enumerate(data["parts"], 1):
        info = terms["parts"][str(i)]
        require(
            info["sha256"] == part["sha256"] and info["network"] == HEADER,
            "Mixed schedule",
        )
        expected[str(i)] += info["counts"].get("rows", 0)
    counts = Counter()
    rates = defaultdict(set)
    groups = defaultdict(set)
    for row in rows(path):
        counts[row["part"]] += 1
        rates[key(row)].add(row["cents"])
        groups[row["npi"], row["county"], row["code"], row["modifier"]].add(
            row["cents"]
        )
    require(counts == expected and counts.total(), "Evidence count differs")
    results = defaultdict(lambda: (set(), set(), set()))
    excluded = Counter()
    for row in rows(path):
        n, c, code, mod = row["npi"], row["county"], row["code"], row["modifier"]
        if len(rates[key(row)]) != 1:
            excluded["billing_conflict"] += 1
        elif len(groups[n, c, code, mod]) != 1:
            excluded["npi_conflict"] += 1
        elif row["setting"] != "outpatient":
            excluded["setting_" + row["setting"]] += 1
        else:
            orgs, npis, cents = results[c, code, mod, row["role"]]
            orgs.add(row["billing_key"])
            npis.add(n)
            cents.add(row["cents"])
            if accepted is not None:
                accepted.append(row)
    listings = {(pid, c) for pid, p in data["plans"].items() for c in p["fips"]}
    require(len(listings) == 486, "Listing count")

    def coverage(keys):
        county_codes = {(c, code) for c, code, _, _ in keys}
        priced = {
            (pid, c) for pid, c in listings if any(co == c for co, _ in county_codes)
        }
        return {
            "codes": sorted({code for _, code in county_codes}),
            "counties": len({c for c, _ in county_codes}),
            "county_codes": len(county_codes),
            "plans": len({pid for pid, _ in priced}),
            "plan_counties": len(priced),
            "excluding_vendor_discrepancy": sum(
                pid not in data["held_vendor_labels"] for pid, c in priced
            ),
            "plan_county_codes": sum(
                co == c for pid, c in listings for co, _ in county_codes
            ),
        }

    return {
        "source_sha256": digest(path),
        "terms_sha256": digest(folder / "terms.json"),
        "roster_sha256": digest(roster),
        "candidate_rows": counts.total(),
        "exclusions": excluded,
        "unmodified": coverage([k for k in results if not k[2]]),
        "af_only": coverage([k for k in results if k[2]]),
        "combined": coverage(results),
        "multiple_billing_keys_unmodified": coverage(
            [k for k, v in results.items() if not k[2] and len(v[0]) >= 2]
        ),
        "leads": [
            {
                "county": c,
                "code": code,
                "modifier": mod,
                "role": role,
                "billing_keys": len(orgs),
                "npis": len(npis),
                "distinct_amounts": len(cents),
            }
            for (c, code, mod, role), (orgs, npis, cents) in sorted(results.items())
        ],
        "new_rates": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(summary(parser.parse_args().folder), sort_keys=True, indent=2))

"""Offline check of the public Nevada approved plan details for repeated county names."""

import argparse
import csv
import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from scripts.discovery_nv import DOI
from scripts.discovery_rates import digest, require

CARRIER = "SilverSummit Healthplan, Inc."
DETAIL = DOI.removesuffix("health-insurance-rates") + "health-rates-details"
CONTROLS = {
    "plan_year": "2027",
    "on_exchange": "Yes",
    "market": "Individual",
    "carrier": CARRIER,
    "age": 21,
    "county": "All",
}


def validate_detail(row, expected, label, old):
    name, metal, on, hsa, county, partial, price, ded, rx = row["cells"]
    pid = expected["hios_id"]
    require(
        row["reported_plan"] == pid
        and row["linked_plan"] in (None, pid)
        and row["county"] == expected["county"]
        and row["detail_page"] == DETAIL
        and row["record"].isdigit(),
        "Nevada identity mismatch",
    )
    require(
        name == expected["name"] == old["name"]
        and on == "Yes"
        and not partial
        and hsa in {"Yes", "No"}
        and metal.removeprefix("Expanded ") == old["metal"]
        and int(ded.replace(",", "").replace("$", "")) == old["ded"][0]
        and county == label.removesuffix(" County")
        and old["id"] == expected["release_id"]
        and old["id"] != pid,
        "Plan detail conflict",
    )
    require(re.fullmatch(r"\$[\d,]+\.\d\d", price), "Unexpected premium")
    cents = int(Decimal(price[1:].replace(",", "")) * 100)
    require(
        cents == old["rates"][expected["rating_area"]][7], "Age-21 premium mismatch"
    )
    phrases = [
        f"{CARRIER} {name} Plan Year: 2027 Market Segment: Individual",
        f"Medical Deductible: {ded} Metal Tier: {metal} Exchange: Yes Drug Deductible: {rx}",
        f"Rate Status: Approved County: {county} Health Savings: {hsa} Approved Cost: {price} Age: 21",
    ]
    require(
        hashlib.sha256("\n".join(phrases).encode()).hexdigest()
        == row["approval_sha256"],
        "Approval phrase drift",
    )
    return cents


def run(records, exceptions, site, out):
    proof = json.loads(records.read_bytes())
    source = json.loads(exceptions.read_bytes())
    require(
        proof["source"] == DOI
        and proof["controls"] == CONTROLS
        and proof["rows"] == 612,
        "Unexpected search filters",
    )
    ids = defaultdict(list)
    seen = set()
    for row in proof["exceptions"]:
        require(row["record"] not in seen, "Duplicate DOI record")
        seen.add(row["record"])
        ids[row["county"], row["reported_plan"]].append(row)
    expected = {(r["county"], r["hios_id"]): r for r in source["exceptions"]}
    require(
        len(ids) == len(expected) == len(source["exceptions"]) == 21
        and ids.keys() == expected.keys()
        and len(seen) == 42,
        "Incomplete correction evidence",
    )
    counties = site / "NV.json"
    require(digest(counties) == source["hashes"]["NV.json"], "County lookup changed")
    names = json.loads(counties.read_bytes())
    result = []
    for (c, pid), r in sorted(expected.items()):
        file = site / "NV27" / (c + ".json")
        require(source["hashes"][file.name] == digest(file), "Prior release changed")
        (plan,) = [
            p
            for p in json.loads(file.read_bytes())["plans"]
            if p["id"] == r["release_id"]
        ]
        a, b = ids[c, pid]
        require(
            a["cells"] == b["cells"] and a["approval_sha256"] == b["approval_sha256"],
            "Conflicting duplicate",
        )
        cents = validate_detail(a, r, names[c][0], plan)
        validate_detail(b, r, names[c][0], plan)
        result.append(
            {
                "state": "NV",
                "year": 2027,
                "issuer": "45142",
                "hios_id": pid,
                "county": c,
                "prior_id": plan["id"],
                "network": r["network"],
                "service_area": r["service_area"],
                "rating_area": r["rating_area"],
                "name": r["name"],
                "age21_monthly_cents": cents,
                "approved_record_1": a["record"],
                "approved_record_2": b["record"],
                "scope": "approved individual exchange listing, age 21",
            }
        )
    out.mkdir(parents=True, exist_ok=False)
    output = out / "corrections.csv"
    with output.open("x", newline="") as f:
        w = csv.DictWriter(f, list(result[0]))
        w.writeheader()
        w.writerows(result)
    report = {
        "source": DOI,
        "details": DETAIL,
        "controls": CONTROLS,
        "checked": proof["checked"],
        "plan_count": len({r["hios_id"] for r in result}),
        "county_count": len({r["county"] for r in result}),
        "plan_county_corrections": len(result),
        "approved_records": len(seen),
        "inputs": {str(p): digest(p) for p in (records, exceptions)},
        "files": {output.name: digest(output)},
        "scope": "Correction of existing 013 IDs only. Age 21 approvals agree. Zero new listings or prices. Recheck benefit documents, provider files and all variant-specific links separately. The off-exchange -00 sample is excluded.",
    }
    (out / "manifest.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n"
    )
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("records", "exceptions", "site", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

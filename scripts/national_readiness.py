"""Compare an offline Marketplace and Medicaid audit to the WA reference.

Inputs are immutable CSV exports. No network requests, rate ingestion or site writes.
See docs/national-readiness.md for column meanings and limitations.
"""

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

STATES = frozenset(
    "AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME MI MN MO "
    "MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY".split()
)
PRICED = {"all files passed", "partial"}
UNPRICED = {"no source", "no verified price", "different year", "no inventory ID"}


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value):
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError(f"Missing or invalid count {value!r}")
    return int(value)


def unique(rows, key):
    result = {}
    for row in rows:
        identity = key(row)
        if not identity or identity in result:
            raise ValueError(f"Missing or duplicate key {identity!r}")
        result[identity] = row
    return result


def evaluate(filings, catalog, geography, medicaid, wa, year):
    """Treat unpaired filings and unknown coverage as gaps, never a successful join."""
    geo = unique(geography, lambda r: r["state"])
    med = unique(medicaid, lambda r: r["state"])
    if geo.keys() != STATES or med.keys() != STATES - {"WA"}:
        raise ValueError("Incomplete geography or Medicaid jurisdiction list")
    if len(wa["plans"]) < 5 or len(wa["services"]) < 27 or len(wa["counties"]) != 39:
        raise ValueError("Incomplete Apple Health baseline")
    topics = {x["id"] for x in wa["services"]}
    plans = {x["id"] for x in wa["plans"]}
    if len(topics) != len(wa["services"]) or len(plans) != len(wa["plans"]):
        raise ValueError("Duplicate Apple Health identifiers")
    if set(wa["priorAuth"]) != topics or any(
        set(values) != plans for values in wa["priorAuth"].values()
    ):
        raise ValueError("Incomplete Apple Health authorization matrix")
    current = unique(catalog, lambda r: (r["state"], r["year"], r["calculator_id"]))
    unique((r for r in catalog if r["hios_id"]), lambda r: (r["year"], r["hios_id"]))
    by_state = defaultdict(list)
    for pid, r in unique(filings, lambda r: r["hios_id"]).items():
        state = r["state"]
        if state not in STATES or not re.fullmatch(r"[0-9]{5}" + state + r"[0-9]{7}", pid):
            raise ValueError(f"Invalid HIOS ID {pid}")
        if r["year"] != str(year) or r["pricing"] not in PRICED | UNPRICED:
            raise ValueError(f"Invalid year or price status for {pid}")
        number(r["projected_member_months"])
        by_state[state].append(r)
    if by_state.keys() != STATES:
        raise ValueError("Incomplete filing jurisdiction list")
    scores = {}
    for state, group in by_state.items():
        counts = defaultdict(int)
        for r in group:
            linked = current.get((state, r["year"], r["base_calculator_id"]))
            priced = r["pricing"] in PRICED
            counts["unpriced_member_months"] += 0 if priced else number(r["projected_member_months"])
            counts["price_evidence"] += priced
            counts["all_price_files"] += r["pricing"] == "all files passed"
            if not r["base_calculator_id"]:
                continue
            if not linked or linked["hios_id"] != r["hios_id"]:
                raise ValueError(f"Invalid catalog link for {r['hios_id']}")
            catalog_status = linked["pricing"].replace("no pricing inventory ID", "no inventory ID")
            if catalog_status != r["pricing"] or bool(number(linked["price_file_count"])) != priced:
                raise ValueError(f"Inconsistent price evidence for {r['hios_id']}")
            counts["catalog"] += 1
            counts["premiums"] += linked["premiums"] == "True"
            counts["benefits"] += linked["benefits"] in {"catalog", "separate plan supplement"}
            if state != "WA":
                areas = number(linked["counties"])
                for k in ("pharmacy", "clinician", "facility_index", "drug_list"):
                    covered = number(linked[k + "_counties"])
                    if not areas or covered > areas:
                        raise ValueError(f"Invalid county count for {r['hios_id']}")
                    counts[k] += covered == areas and areas > 0
        scores[state] = (counts, len(group))
    baseline, size = scores["WA"]
    if any(baseline[k] != size for k in ("catalog", "premiums", "benefits", "price_evidence")):
        raise ValueError("WA reference is incomplete")
    result = []
    for state, (counts, total) in scores.items():
        gaps = []
        for k in ("catalog", "premiums", "benefits", "price_evidence", "all_price_files"):
            if counts[k] * size < baseline[k] * total:
                gaps.append(k)
        g = geo[state]
        for k in ("registry_records", "clinician_records", "hospitals", "surgery_centers",
                  "health_centers", "zip_county_pairs", "catalog_areas"):
            if not number(g[k]):
                gaps.append(k)
        if g["unmatched_areas"].strip():
            gaps.append("ZIP crosswalk")
        if state != "WA":
            m = med[state]
            if number(m["min_related_topics"]) > number(m["max_related_topics"]) or (
                number(m["max_related_topics"]) > len(topics)
            ):
                raise ValueError(f"Invalid Medicaid topic range for {state}")
            if not number(m["plan_count"]):
                gaps.append("Medicaid program model review")
            if m["county_filter"] != "True" and not number(m["towns"]) and m.get("statewide") != "True":
                gaps.append("Medicaid geography")
            if number(m["min_related_topics"]) < len(topics):
                gaps.append("Medicaid topics")
            if number(m["unresolved"]):
                gaps.append("Medicaid references")
            for k in ("pharmacy", "clinician", "facility_index", "drug_list"):
                if counts[k] < total:
                    gaps.append(k)
        result.append({
            "state": state, "filings": total,
            **{k: counts[k] for k in ("catalog", "premiums", "benefits", "price_evidence",
                                        "all_price_files", "unpriced_member_months")},
            **{k: counts[k] if state != "WA" else None
               for k in ("pharmacy", "clinician", "facility_index", "drug_list")},
            "status": "reference" if state == "WA" else "gaps" if gaps else "review",
            "gaps": " | ".join(gaps),
        })
    return sorted(result, key=lambda v: (-v["unpriced_member_months"], v["state"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("--year", type=int, default=2027)
    parser.add_argument("--medicaid", type=Path)
    args = parser.parse_args()
    rows = evaluate(
        read(args.audit / f"filings-{args.year}.csv"), read(args.audit / "reconciled.csv"),
        read(args.audit / "geography.csv"), read(args.medicaid or args.audit / "medicaid-states.csv"),
        json.loads((args.audit / "wa-check.json").read_text()), args.year,
    )
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()

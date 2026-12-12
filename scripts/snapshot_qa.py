"""Compare a complete proposed region snapshot with the last reviewed data."""
import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path


def inventory(folder):
    def read(name):
        return json.loads((folder / f"{name}.json").read_text())

    meta = read("meta")
    rx = read("pharmacies")
    finders = read("pharmacy-finders")
    areas = read("areas")
    complaints = read("complaints")
    leads = read("area-leads")
    dates = {"Costs": meta["built"], "Area leads": leads["built"], "Areas": areas["checked"],
             "Complaints": complaints["checked"], "Finder matches": finders["checked"],
             "Ambetter": rx["updated"], "Wellpoint": finders["wellpointPublished"],
             **{f"CHPW {year}": day for year, day in rx["chpwUpdated"].items()}}
    counts = {"Pharmacies": len(rx["rows"]), "Formularies": len(read("services")["lists"]),
              "Authorization examples": len(complaints["approval"]["examples"]),
              "Complaint listings": len(complaints["businesses"])}
    for key in ("doctors", "clinics", "prices", "services", "drugs"):
        counts[key.title()] = meta[key]
    for carrier, total in meta["prices_by_carrier"].items():
        counts[f"Prices · {carrier}"] = total
    for carrier, total in Counter(c for row in finders["matches"].values() for c in row).items():
        counts[f"Finder · {carrier}"] = total
    exact = sum(isinstance(hit.get("regence"), dict) for hit in finders["matches"].values())
    if exact:
        counts["Regence · matching pharmacy ID and street"] = exact
    for carrier, places in leads["cities"].items():
        counts[f"Possible cities · {carrier}"] = sum(map(len, places.values()))
    for year, plans in read("plans").items():
        for carrier, total in Counter(p["carrier"] for p in plans["plans"]).items():
            counts[f"Plans · {year} · {carrier}"] = total
        for carrier in areas["years"][year]["networks"]:
            counts[f"Medical network document · {year} · {carrier}"] = 1
    for name, label, fields, stamp in (
        ("locations", "Address matches", ["centers", "hospitals", "pharmacies"], "checked"),
        ("community", "Health centers", ["centers", "hospitals"], "centersDate"),
        ("practices", "CMS clinicians", ["people"], "released"),
        ("marketplace", "Exchange examples", ["examples"], "checked"),
        ("hospital-prices", "Hospital prices", ["hospitals"], "checked"),
        ("rx-identity", "FDA drug identities", ["drugs"], "ndcDate"),
        ("meps", "MEPS", ["cohorts"], None),
    ):
        if not (folder / f"{name}.json").exists():
            continue  # old snapshots can predate a source
        data = read(name)
        if stamp:
            dates[label] = data[stamp]
        for key in fields:
            counts[f"{label} · {key}"] = len(data[key])
        if name == "community":
            dates.update({f"CMS · {k}": v for k, v in data["releases"].items()})
            hospitals = data["hospitals"].values()
            for field in ("stars", "tier", "fees", "survey", "safety", "infection"):
                counts[f"Hospital records · {field}"] = sum(bool(h.get(field)) for h in hospitals)
        if name == "rx-identity":
            dates["Orange Book file"] = data["orangeFileDate"]
    return dates, counts


def compare(old, new):
    dates, counts = old
    updated, totals = new
    issues = []
    print("### Source and build dates\n\nDataset | Previous | Proposed\n---|---|---")
    for name in sorted(dates.keys() | updated.keys()):
        print(f"{name} | {dates.get(name, '—')} | {updated.get(name, '—')}")
        if name not in updated or date.fromisoformat(updated[name]) < date.fromisoformat(dates.get(name, '0001-01-01')):
            issues.append(f"Missing or older date for {name}")
    print("\n### Inventory\n\nMeasure | Previous | Proposed | Change\n---|---:|---:|---:")
    for name in sorted(counts.keys() | totals.keys()):
        before, after = counts.get(name, 0), totals.get(name, 0)
        print(f"{name} | {before:,} | {after:,} | {after - before:+,}")
        if not after or after < before * 0.9:
            issues.append(f"Missing or down more than 10% for {name}")
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("proposed", type=Path)
    args = parser.parse_args()
    problems = compare(inventory(args.previous), inventory(args.proposed))
    if problems:
        print("\n### Review required\n")
        for problem in problems:
            print(f"- {problem}")
        raise SystemExit(1)

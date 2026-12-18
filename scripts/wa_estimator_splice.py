"""Splice a rate rebuild into the published WA estimator data.

Usage (from the repository root):
  .venv/bin/python -B -m scripts.wa_estimator_splice NEW_SITE_WA [--king KING_DATA] [--write]

NEW_SITE_WA is a copy of site/wa whose county data was republished by
benefitpredict.regions.wa.county_rates from the release inputs (see
scripts/wa_estimator_inputs.py). KING_DATA is a King data folder rebuilt by
benefitpredict.regions.wa.king.build from the same inputs.

Rate-derived files are replaced. In services.json only each service's rate
fields change: drug coverage, list dates and links written by later pipeline
steps (wa_bundles and others) stay as published. Without --write it reports.
"""

import json
import sys
from pathlib import Path

from benefitpredict.regions.wa import wa_data_root

PUB = wa_data_root()
COUNTY_FILES = ("clinics", "clinic-prices", "doctors", "meta", "zips", "clinic-locations")
KING_FILES = ("clinics", "clinic-prices", "doctors", "clinic-locations")
SERVICE_FIELDS = ("price", "clinics", "hospital")
KING_META = ("built", "clinics", "doctors", "prices", "prices_by_carrier", "off_network", "carriers")


def read(p):
    return json.loads(p.read_text())


def write(p, data):
    # Keep each file's existing ending: county_rates adds a newline, the King build does not.
    end = "\n" if not p.exists() or p.read_bytes().endswith(b"\n") else ""
    # wa_community writes practice hints with sorted keys.
    ordered = p.name == "practices.json"
    p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=ordered) + end)


def services(published, new):
    fresh = {s["id"]: s for s in new["services"]}
    if set(fresh) != {s["id"] for s in published["services"]}:
        raise ValueError("service list changed")
    changed = 0
    for s in published["services"]:
        for field in SERVICE_FIELDS:
            if field in fresh[s["id"]]:
                changed += s.get(field) != fresh[s["id"]][field]
                s[field] = fresh[s["id"]][field]
            else:
                s.pop(field, None)
    if "facility" in new:
        published["facility"] = new["facility"]
    return published, changed


def main():
    new = Path(sys.argv[1])
    king = Path(sys.argv[sys.argv.index("--king") + 1]) if "--king" in sys.argv else None
    out, report = {}, {}
    for folder in sorted(new.glob("*/data")):
        county = folder.parent.name
        if county == "king" or county == "codes":
            continue
        pub = PUB / county / "data"
        for name in COUNTY_FILES:
            out[pub / f"{name}.json"] = read(folder / f"{name}.json")
        data, changed = services(read(pub / "services.json"), read(folder / "services.json"))
        out[pub / "services.json"] = data
        # scripts/wa_community.py only keeps practice hints for doctors shown in the county.
        shown = {str(d[0]) for d in out[pub / "doctors.json"]["doctors"]}
        hints = read(pub / "practices.json")
        hints["people"] = {k: v for k, v in hints["people"].items() if k in shown}
        out[pub / "practices.json"] = hints
        old, fresh = read(pub / "meta.json"), read(folder / "meta.json")
        report[county] = dict(services=changed, prices=[old["prices"], fresh["prices"]],
                              clinics=[old["clinics"], fresh["clinics"]], doctors=[old["doctors"], fresh["doctors"]])
    if king:
        pub = PUB / "king/data"
        for name in KING_FILES:
            out[pub / f"{name}.json"] = read(king / f"{name}.json")
        for f in sorted((king / "prices").glob("*.json")):
            out[pub / "prices" / f.name] = read(f)
        data, changed = services(read(pub / "services.json"), read(king / "services.json"))
        out[pub / "services.json"] = data
        meta, fresh = read(pub / "meta.json"), read(king / "meta.json")
        report["king"] = dict(services=changed, **{k: [meta.get(k), fresh.get(k)] for k in ("clinics", "doctors", "prices")})
        meta.update({k: fresh[k] for k in KING_META if k in fresh})
        out[pub / "meta.json"] = meta
        # county_rates stamps every county with King's build date.
        for path, data in out.items():
            if path.name == "meta.json" and path.parent.parent.name != "king":
                data["built"] = meta["built"]
    print(json.dumps(report, indent=1))
    if "--write" in sys.argv:
        for path, data in out.items():
            write(path, data)
        print("written", len(out))


if __name__ == "__main__":
    main()

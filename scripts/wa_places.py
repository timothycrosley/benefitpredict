"""Build Washington hospital and community clinic listings without inferring networks."""

import argparse
import json
import tempfile
from datetime import datetime
from pathlib import Path

from benefitpredict.regions.wa.state_filings import COUNTIES

if __package__:
    from .community import CMS, HRSA, cms_file, csv_rows, download
else:
    from community import CMS, HRSA, cms_file, csv_rows, download


def build(folder):
    meta = {d["identifier"]: d for d in json.loads(download(folder, "cmsmetadata", CMS).read_text())}
    counties = {county: [] for county in sorted(COUNTIES)}
    dates = set()
    for row in csv_rows(download(folder, "centers.csv", HRSA)):
        if not row["State and County Federal Information Processing Standard Code"].startswith("53"):
            continue
        if row["Site Status Description"] != "Active":
            continue
        dates.add(datetime.strptime(row["Data Warehouse Record Create Date"], "%m/%d/%Y").date().isoformat())
        counties[row["County Equivalent Name"]].append(dict(
            name=row["Site Name"], city=row["Site City"], address=row["Site Address"],
            zip=row["Site Postal Code"][:5], phone=row["Site Telephone Number"],
            setting=row["Health Center Service Delivery Site Location Setting Description"],
            kind=row["Health Center Location Type Description"]))
    seen = set()
    for row in csv_rows(cms_file(folder, meta, "xubh-q36u", "hospital.csv")):
        if row["State"] != "WA":
            continue
        ccn = row["Facility ID"]
        if ccn in seen:
            raise ValueError("Duplicate hospital in CMS file")
        seen.add(ccn)
        stars = row["Hospital overall rating"]
        counties[row["County/Parish"].title()].append(dict(
            ccn=ccn, name=row["Facility Name"].title(), city=row["City/Town"].title(),
            address=row["Address"].title(), zip=row["ZIP Code"], phone=row["Telephone Number"],
            stars=int(stars) if stars in {"1", "2", "3", "4", "5"} else None))
    if len(dates) != 1 or len(seen) < 90 or sum(map(len, counties.values())) - len(seen) < 350:
        raise ValueError("Review Washington facility coverage before updating")
    for rows in counties.values():
        rows.sort(key=lambda r: ("ccn" not in r, r.get("kind") != "Permanent", r["city"], r["name"]))
    return dict(centersDate=dates.pop(), hospitalsDate=meta["xubh-q36u"]["modified"], counties=counties)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        folder = args.cache or Path(tmp)
        folder.mkdir(exist_ok=True, parents=True)
        data = build(folder)
    from benefitpredict.regions.wa import wa_data_root

    target = wa_data_root() / "data/places.json"
    target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(sum(map(len, data["counties"].values())), "facilities. No records in",
          [k for k, rows in data["counties"].items() if not rows])

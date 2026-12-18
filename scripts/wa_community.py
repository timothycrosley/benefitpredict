"""Build community, locations and practice records for Washington outside King."""

import argparse
import csv
import io
import json
import re
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

import httpx

if __package__:
    from . import community as source
    from . import locations, wa_places
else:
    import community as source
    import locations
    import wa_places

from benefitpredict.regions.wa import wa_data_root

ROOT = wa_data_root()
TIER_URL = source.DOH + "/sites/default/files/2022-10/HospitalTierListing.pdf"
LINKS = Path(__file__).with_name("wa_hospitals.csv")
VARIANTS = Path(__file__).with_name("wa_hospital_streets.csv")
POINTS = Path(__file__).with_name("wa_hospital_points.csv")
GIS = "https://fortress.wa.gov/doh/base/gis/hospitals.zip"


def output(county):
    return ROOT / county.lower().replace(" ", "-") / "data"


def practices(cache, meta, counties):
    # Match only doctors shown in this county, and only practice ZIPs in the county.
    codes = defaultdict(list)
    people = {c: defaultdict(set) for c in counties}
    allowed = {}
    for c in counties:
        folder = output(c)
        allowed[c] = {
            str(d[0])
            for d in json.loads((folder / "doctors.json").read_text())["doctors"]
        }
        for z in json.loads((folder / "zips.json").read_text()):
            codes[z].append(c)
    path = source.cms_file(cache, meta, "mj5m-pzi6", "clinicians.csv")
    for r in source.csv_rows(path):
        if r["State"] != "WA":
            continue
        for c in codes.get(r["ZIP Code"][:5], ()):
            if r["NPI"] in allowed[c]:
                people[c][r["NPI"]].add((r["pri_spec"].title(), r["City/Town"].title()))
    if sum(map(len, people.values())) < 1000:
        raise ValueError("Review statewide clinician matches")
    return {
        c: {
            "released": meta["mj5m-pzi6"]["released"],
            "people": {k: sorted(v) for k, v in rows.items()},
        }
        for c, rows in people.items()
    }


def geocode(cache, hospitals):
    # Only published facility addresses go to the Census geocoder.
    path = cache / "wa-hospitals-census.csv"
    if not path.exists():
        addresses = io.StringIO()
        writer = csv.writer(addresses)
        for uid, h in hospitals.items():
            writer.writerow([uid, h["address"], h["city"], "WA", h["zip"]])
        res = httpx.post(
            locations.CENSUS,
            data={"benchmark": locations.BENCHMARK},
            timeout=120,
            files={"addressFile": ("addresses.csv", addresses.getvalue(), "text/csv")},
        )
        res.raise_for_status()
        path.write_text(res.text)
    variants = {
        r["ccn"]: (r["cms_address"], r["census_address"])
        for r in source.csv_rows(VARIANTS)
    }
    seen = set()
    pins = {}
    for row in csv.reader(io.StringIO(path.read_text())):
        uid, original, status = row[:3]
        if uid in seen or uid not in hospitals:
            raise ValueError("Unexpected geocoding response ID")
        seen.add(uid)
        h = hospitals[uid]
        expected = f"{h['address']}, {h['city']}, WA, {h['zip']}"
        if original.upper() != expected.upper():
            raise ValueError(f"Review stale geocode for {uid}")
        if status != "Match":
            continue
        quality, matched, coords = row[3:6]
        if not matched.endswith(", WA, " + h["zip"]):
            continue
        if quality == "Exact" or (
            quality == "Non_Exact" and variants.get(uid) == (original.upper(), matched)
        ):
            pins[uid] = point(*coords.split(","))
    if seen != hospitals.keys() or len(pins) < len(hospitals) * 0.8:
        raise ValueError("Review low Census address coverage")
    return pins


def point(x, y):
    x, y = float(x), float(y)
    if not (-125 < x < -116.8 and 45.5 < y < 49.1):
        raise ValueError(f"Review WA coordinates {x},{y}")
    return [round(x, 6), round(y, 6)]


def locations_by_county(cache, data, hospitals):
    pins = geocode(cache, hospitals)
    # Fall back to individually reviewed DOH sites only for unchanged facilities.
    gis = set()
    for row in source.csv_rows(POINTS):
        ccn = row["ccn"]
        h = hospitals.get(ccn)
        if not h or ccn in pins or row["cms_name"] != h["cmsName"]:
            continue
        if row["cms_address"] == f"{h['address']}, {h['city']}, WA, {h['zip']}":
            gis.add(ccn)
            pins[ccn] = point(row["lon"], row["lat"])
    centers = {}
    for r in source.csv_rows(cache / "centers.csv"):
        if (
            not r[
                "State and County Federal Information Processing Standard Code"
            ].startswith("53")
            or r["Site Status Description"] != "Active"
        ):
            continue
        x, y = (
            r["Geocoding Artifact Address Primary X Coordinate"],
            r["Geocoding Artifact Address Primary Y Coordinate"],
        )
        if x and y:
            centers[
                "|".join((r["Site Name"], r["Site Address"], r["Site Postal Code"][:5]))
            ] = point(x, y)
    results = {}
    for c, records in data.items():
        keys = {
            "|".join((s["name"], s["address"], s["zip"])) for s in records["centers"]
        }
        results[c] = {
            "checked": date.today().isoformat(),
            "sources": {
                "hrsa": source.HRSA,
                "census": locations.CENSUS,
                "benchmark": locations.BENCHMARK,
            },
            "centers": {k: centers[k] for k in keys if k in centers},
            "hospitals": {k: pins[k] for k in records["hospitals"] if k in pins},
            "pharmacies": {},
        }
        ids = sorted(gis.intersection(records["hospitals"]))
        if ids:
            results[c]["sources"]["doh"] = {
                "url": GIS,
                "date": "2020-09-02",
                "hospitals": ids,
            }
    return results


def build(cache, meta):
    places = wa_places.build(cache)
    tier_date, tiers = source.tiers(source.download(cache, "tier.pdf", TIER_URL))
    policies = source.policies(
        source.download(
            cache, "policies", source.BASE + "hospital-policies"
        ).read_text()
    )
    links = {r["ccn"]: r for r in source.csv_rows(LINKS)}
    licenses = {int(r["license"]) for r in links.values()}
    if len(licenses) != len(links):
        raise ValueError("Review duplicate hospital licenses")
    fees = source.fee_reports(cache, licenses)
    by_id = {
        r["Facility ID"]: r
        for r in source.csv_rows(cache / "hospital.csv")
        if r["State"] == "WA"
    }
    data = {}
    hospitals = {}
    for county, rows in places["counties"].items():
        if county == "King":
            continue
        local = {}
        centers = []
        for row in rows:
            if "ccn" not in row:
                row["type"] = row.pop("kind")
                centers.append(row)
                continue
            ccn = row.pop("ccn")
            if not re.fullmatch("50[A-Z0-9]{4}", ccn):
                raise ValueError(ccn)
            raw = by_id[ccn]
            row["cmsName"] = raw["Facility Name"]
            row["address"] = raw["Address"]
            row["city"] = raw["City/Town"]
            row["birth"] = (
                raw["Meets criteria for birthing friendly designation"] == "Y"
            )
            if ccn in links:
                link = links[ccn]
                number = int(link["license"])
                if (link["cms_name"], link["county"], int(link["tier"])) != (
                    raw["Facility Name"],
                    county,
                    tiers[number],
                ):
                    raise ValueError(f"Review changed DOH match for {ccn}")
                name = link["policy_name"]
                row.update(
                    license=number,
                    tier=tiers[number],
                    policy=policies[name],
                    fees=fees.get(number),
                )
                row["name"] = name
            local[ccn] = hospitals[ccn] = row
        data[county] = {
            "county": county,
            "hospitals": local,
            "centers": centers,
            "centersDate": places["centersDate"],
            "tierDate": tier_date,
            "tierSource": TIER_URL,
            "releases": {
                k: meta[k]["released"] for k in ["xubh-q36u", *source.MEASURES]
            },
        }
    if links.keys() - hospitals.keys():
        raise ValueError("Missing previously reviewed hospital")
    source.add_measures(cache, meta, hospitals)
    pins = locations_by_county(cache, data, hospitals)
    for h in hospitals.values():
        h["city"] = h["city"].title()
        h["address"] = re.sub(
            r"\b([NS][EW]?|[EW]|MLK|PO|JR)\b",
            lambda m: m[0].upper(),
            h["address"].title(),
            flags=re.IGNORECASE,
        )
        h["address"] = re.sub(
            r"(?<=\d)(Th|St|Nd|Rd)\b", lambda m: m[0].lower(), h["address"]
        )
    return data, pins


def main(cache):
    cache.mkdir(exist_ok=True, parents=True)
    meta = {
        r["identifier"]: r
        for r in json.loads(
            source.download(cache, "cmsmetadata", source.CMS).read_text()
        )
    }
    records, pins = build(cache, meta)
    print(
        "Hospitals, centers, hospital pins, center pins:",
        *(
            sum(len(v[k]) for v in by_county.values())
            for by_county in (records, pins)
            for k in ("hospitals", "centers")
        ),
        flush=True,
    )
    clinicians = practices(cache, meta, records)
    print("Practice matches:", sum(len(d["people"]) for d in clinicians.values()))
    for key, data in [
        ("community", records),
        ("locations", pins),
        ("practices", clinicians),
    ]:
        for county, rows in data.items():
            path = output(county) / (key + ".json")
            path.with_suffix(".tmp").write_text(
                json.dumps(
                    rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                )
                + "\n"
            )
            path.with_suffix(".tmp").replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Reuse files from a single snapshot")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        main(args.cache or Path(tmp))

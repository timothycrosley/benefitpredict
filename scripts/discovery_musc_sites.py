"""MUSC follow-up, retained partial samples only. No global conflict resolution."""

import csv
import json
from pathlib import Path

import duckdb

from scripts.discovery_enrollments import CMS, query
from scripts.discovery_enrollments import PINS as CMS_PINS
from scripts.discovery_musc import AUDIT, BASKET, ORG, PINS, PRIOR, D
from scripts.discovery_musc_full import FIELDS, assessment, matches, usage
from scripts.discovery_rates import digest, require

SITE_DIR = Path("build/discovery-musc-sites")
PIN = "92d9bf9276fc4e7851484157b6d8c81ea0e344d01a466ccc3c8da30570b71a83"
SITES = {
    "marion": (
        "45067",
        "420055",
        "1447723945|1962975466",
        "2829 E HIGHWAY 76",
        "MULLINS",
        "29574",
    ),
    "black-river": (
        "45089",
        "420117",
        "1841914298",
        "3555 N WILLIAMSBURG COUNTY HWY",
        "CADES",
        "29518",
    ),
    "orangeburg": (
        "45075",
        None,
        "1770280299|1710683354",
        "3000 SAINT MATTHEWS RD",
        "ORANGEBURG",
        "29115",
    ),
}


def read(k):
    return json.loads((SITE_DIR / (k + ".json")).read_text())


def enrollments(key):
    _county, ccn, npis, address, city, zip5 = SITES[key]
    result = {}
    for n in npis.split("|"):
        (r,) = read("NPPES-" + n)["results"]
        (a,) = [v for v in r["addresses"] if v["address_purpose"] == "LOCATION"]
        (tax,) = [v["code"] for v in r["taxonomies"] if v["primary"]]
        swing = n == "1962975466"
        require(
            r["number"] == n
            and r["basic"]["status"] == "A"
            and r["enumeration_type"] == "NPI-2"
            and r["basic"]["organization_name"] == ORG
            and a["city"] == city
            and a["state"] == "SC"
            and a["postal_code"][:5] == ("29118" if key == "orangeburg" else zip5)
            and a["address_1"] == address
            and tax == ("275N00000X" if swing else "282N00000X"),
            "NPPES location",
        )
        rows = read(n)
        if not ccn:
            require(rows == [], "Orangeburg enrollment changed")
        else:
            (v,) = rows
            require(
                v["NPI"] == n
                and v["CCN"] == ("42U055" if swing else ccn)
                and v["ORGANIZATION NAME"] == ORG
                and v["ADDRESS LINE 1"] == address
                and not v["ADDRESS LINE 2"]
                and v["CITY"] == city
                and v["STATE"] == "SC"
                and v["ZIP CODE"][:5] == zip5,
                "CMS location",
            )
            if not swing:
                require(
                    read(ccn) == rows and v["SUBGROUP - ACUTE CARE"] == "Y",
                    "CCN agreement",
                )
            else:
                require(
                    v["PRACTICE LOCATION TYPE"] == "HOSPITAL SWING-BED UNIT", "Unit"
                )
        result[n] = {
            "taxonomy": tax,
            "nppes_zip": a["postal_code"][:5],
            "address": address,
            "nppes": "https://npiregistry.cms.hhs.gov/api/?version=2.1&number=" + n,
            "cms_npi": query(n)[2],
            "location_type": rows[0]["PRACTICE LOCATION TYPE"] if rows else None,
            "ccn": rows[0]["CCN"] if rows else None,
        }
    return result


def sample(key, basket):
    county, ccn, npis, _, city, zip5 = SITES[key]
    seen = []
    edges = set()
    ranges = []
    for path in sorted(D.glob(key + "*.info")):
        url, stamp = path.read_text().splitlines()
        raw = path.with_suffix(".bin").read_bytes()
        offset = int(path.stem[len(key) :] or 0)
        status, size, units, span, etag = stamp.split()
        selection, total = span.split("/")
        require(
            status == "206"
            and int(size) == len(raw)
            and units == "bytes"
            and selection == f"{offset}-{offset + len(raw) - 1}"
            and url in (D / "muschealth.org.txt").read_text(),
            "Range",
        )
        if offset == 0:
            ref = (url, total, etag)
            reader = csv.reader(raw.decode("utf-8-sig").splitlines())
            next(reader)
            h = next(reader)
            require(
                h[1] in {"2026-04-01", "4/1/2026"}
                and h[2] == "3.0.0"
                and h[5] == npis
                and city in h[4].upper()
                and zip5 in h[4]
                and next(reader) == FIELDS,
                "Header",
            )
            require(
                any(
                    matches(r) and r[11] == "TC" and not r[16]
                    for r in reader
                    if len(r) == 27
                ),
                "Expected placeholder",
            )
        else:
            items = [
                next(csv.reader([line.decode()], strict=True))
                for line in raw.split(b"\n")[1:-1]
            ]
            require(all(len(r) == 27 for r in items), "CSV shape")
            edges.update([items[0][1], items[-1][1]])
            for line, r in enumerate(items, 2):
                if matches(r):
                    require(
                        not assessment(r) and usage(r[22]) == "missing",
                        "Usage or term changed",
                    )
                    seen.append([path.stem, line, r[1], r[16], r[1] in basket])
        require(ref == (url, total, etag), "Source changed")
        ranges.append([path.stem, offset, len(raw)])
    require(len({r[2] for r in seen}) == len(seen), "Multiple amounts")
    return {
        "county_target": county,
        "header": h[:7],
        "cms_ccn": query(ccn)[2] if ccn else None,
        "enrollments": enrollments(key),
        "url": ref[0],
        "length": int(ref[1]),
        "etag": ref[2],
        "ranges": ranges,
        "missing_usage_count": len(seen),
        "interior": [v for v in seen if v[2] not in edges],
        "boundary_held": [v for v in seen if v[2] in edges],
    }


def run():
    require(
        digest(SITE_DIR / "sources.json") == PIN
        and digest(AUDIT) == PRIOR
        and digest(BASKET) == PINS[BASKET]
        and digest(CMS) == CMS_PINS[CMS],
        "Recheck inputs",
    )
    for k, v in read("sources").items():
        require(digest(Path(k)) == v, "Source changed")
    with CMS.open() as f:
        sites = {r["Facility ID"]: r for r in csv.DictReader(f)}
    require(
        sites["420055"]["County/Parish"] == "MARION"
        and sites["420055"]["Address"] == "2829 E HWY 76"
        and "420117" not in sites,
        "Reference change",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "40MB", "temp_directory": ""}
    ) as db:
        basket = {r[0] for r in db.execute(f"select code from '{BASKET}'").fetchall()}
    prior = json.loads(AUDIT.read_text())
    plans = sorted(
        k
        for k, v in prior["plans"].items()
        if v["network"] == "SCN001"
        and v["name"].startswith("BlueEssentials ")
        and "01" in v["variants"]
    )
    require(
        len(plans) == 11
        and all(
            {
                r["plan_id"]
                for r in prior["offerings"]
                if r["county"] == county
                and r["plan_id"] in plans
                and r["prior_basket"] == 0
            }
            == set(plans)
            for county, *_ in SITES.values()
        ),
        "Reference gap",
    )
    results = {k: sample(k, basket) for k in SITES}
    return {
        "checked": "2026-12-25",
        "inputs": PIN,
        "prior": PRIOR,
        "cms_sha256": CMS_PINS[CMS],
        "basket_sha256": PINS[BASKET],
        "plans": plans,
        "sites": results,
        "locator": "https://muschealth.org/cms-hpt.txt",
        "system": "https://muschealth.org/patients-visitors/billing/insurance",
        "fields": ["range", "physical_line", "hcpcs", "dollars", "basket"],
        "limits": "April 1 2026 samples only. Exact BCBS BlueEssentials Exchange outpatient facility schedules, no reported usage. Marion SWING-BED unit excluded. Other hospital practice location, no fee NPI per row. Black River directional mismatch and absent roster CCN. Orangeburg HPT ZIP 29115 conflicts with NPPES 29118, no direct enrollment. Prefix TC rows without amount excluded. No full-source uniqueness, volume, provider availability or 2027 terms established.",
        "direct_added": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

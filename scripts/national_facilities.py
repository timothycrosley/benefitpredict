"""Publish locally searchable facility networks by county, plan and year."""

import argparse
import csv
import gzip
import json
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import ijson
from national_clinicians import URLS
from national_pharmacies import GENERIC_SITES, RETAIL_TYPES
from national_places import US, save, zip_info
from national_rx import download, filename

EXTRA = Path(__file__).with_suffix(".txt").read_text().splitlines()

NC = "https://assets.bcbsnc.com/assets/cms/data/providers-"
CATEGORIES = {
    "HOSPITAL": "Hospital",
    "AMBULATORY SURGERY CENTER": "Surgery center",
    "REFERENCE LAB": "Lab",
    "RHC": "Rural health clinic",
    "FQHC": "Community health center",
    "CLINIC": "Clinic",
    "DME": "Medical equipment",
    "ANCILLARY": "Ancillary services",
    "ANCILLARY PROVIDERS": "Ancillary services",
}


# Use exact directory terms. Never promote a generic facility to a hospital.
for label, names in {
    "Imaging center": [
        "MRI FACILITY",
        "IMAGING CENTER",
        "RADIOLOGY FACILITY",
        "RADIOLOGY CENTER",
        "MAGNETIC RESONANCE IMAGING",
    ],
    "Lab or imaging": ["LAB/PATHOLOGY/RADIOLOGY"],
    "Medical practice": [
        "ALLIED - MEDICAL PRACTICE",
        "MEDICAL GROUP/MULTI-SPECIALTY",
        "CLINIC OR GROUP PRACTICE",
    ],
    "Hospital": [
        "HOSPITALS",
        "HOSPITALS - GENERAL ACUTE CARE HOSPITAL",
        "GENERAL ACUTE CARE HOSPITAL",
        "ACUTE CARE HOSPITAL",
        "HOSPITAL (ACUTE)",
        "CRITICAL ACCESS HOSPITAL",
        "INDIAN HEALTH HOSPITAL",
    ],
    "Psychiatric hospital": [
        "PSYCHIATRIC HOSPITAL",
        "PSYCHIATRIC HOSPITALS",
        "HOSPITALS - PSYCHIATRIC HOSPITAL",
    ],
    "Surgery center": [
        "SURGICAL CENTERS",
        "AMBULATORY HEALTH CARE FACILITIES - AMBULATORY SURGICAL",
        "AMBULATORY SURGICAL FACILITY",
        "AMBULATORY SURGICAL CENTER (ASC)",
        "AMBULATORY SURGICAL CENTER",
        "AMBULATORY SURG CNTR",
        "AMBULATORY SURGICAL SERVICES",
    ],
    "Urgent care": [
        "URGENT CARE FACILITY",
        "URGENT CARE",
        "URGENT CARE CENTER",
        "URGENT CARE CENTERS",
        "URGENT CARE FACILITIES",
        "URGENT CARE / AFTER HOURS CLINIC",
    ],
    "Lab": [
        "LABORATORY",
        "INDEPENDENT LAB",
        "INDEPENDENT LABORATORY",
        "LABORATORIES",
        "LABORATORY DIAGNOSTIC",
        "LABORATORY PATIENT SITE",
    ],
    "Clinic": ["CLINIC/CENTER", "RETAIL HEALTH CLINIC"],
    "Mental health clinic": [
        "COMMUNITY MENTAL HEALTH CLINIC",
        "MENTAL HEALTH CLINIC",
        "OUTPATIENT MENTAL HEALTH FAC",
    ],
    "Community health center": [
        "FEDERALLY QUALIFIED HEALTH CTR",
        "AMBULATORY HEALTH CARE FACILITIES - FEDERALLY QUALIFIED HEALTH CENTER (FQHC)",
        "FEDERALLY QUALIFIED HEALTH CENTER (FQHC)",
        "FEDERALLY QUALIFIED HEALTH CENTER",
    ],
    "Rural health clinic": [
        "RURAL HEALTH CENTER",
        "RURAL HEALTH FACILITY",
        "RURAL HEALTH CLINIC",
    ],
    "Dialysis": [
        "DIALYSIS CENTERS",
        "FS DIALYSIS FACILITY",
        "AMBULATORY HEALTH CARE FACILITIES - END-STAGE RENAL DISEASE (ESRD) TREATMENT",
        "DIALYSIS",
        "RENAL DIALYSIS CENTER",
        "DIALYSIS CENTER",
        "DIALYSIS FACILITY",
        "DIALYSIS SERVICES",
        "RENAL DIALYSIS FACILITY",
        "RENAL DIALYSIS UNIT",
    ],
    "Medical equipment": [
        "DURABLE MEDICAL EQUIPMENT",
        "MEDICAL EQUIPMENT",
        "DME SUPPLIER",
        "MEDICAL SUPPLY CO",
        "DURABLE MEDICAL EQUIP SUPPLIER",
    ],
    "Skilled nursing": [
        "EXTENDED CARE FACILITY (SNF)",
        "SKILLED NURSING FACILITY",
        "SKILLED NURSING",
        "SKILLED NURSING FAC",
    ],
    "Hospice": [
        "FS HOSPICE FACILITY",
        "AGENCIES - HOSPICE CARE, COMMUNITY BASED",
        "HOSPICE",
        "HOSPICE CARE",
        "HOSPICE PROVIDER",
    ],
    "Home health": [
        "AGENCIES - HOME HEALTH",
        "HOME HEALTH CARE",
        "HOME HEALTH SERVICES",
        "HOME HEALTH",
        "HOME HEALTH AGENCY",
        "HOME HEALTH AGENCIES",
    ],
    "Rehabilitation": [
        "REHABILITATION FACILITY",
        "OUTPATIENT REHABILITATION",
        "REHAB FACILITY-OUTPATIENT",
        "COMPREHENSIVE OUTPT REHAB FAC",
    ],
    "Other facility": ["HOSPITALS AND FACILITIES", "INSTITUTION", "FACILITY"],
}.items():
    CATEGORIES.update(dict.fromkeys(names, label))


def inputs(cache):
    for url in EXTRA:
        yield filename(cache / "networks", url)
    for n in (1, 2):
        yield filename(cache / "providers", NC + str(n) + ".json")
    for url in (
        Path(__file__).with_name("national_pharmacies.txt").read_text().splitlines()
    ):
        if "provider_facility_" in url or "/acadirectory/" in url:
            yield filename(cache / "networks", url)
    for url in URLS:
        if (
            "provider_individual_" not in url
            and "medical_provider_INDIVIDUAL" not in url
            and not url.startswith(NC)
        ):
            yield filename(cache / "providers", url)


def listings(row, postal, catalogs):
    if row.get("type") != "FACILITY" or not re.fullmatch(
        r"\d{10}", str(row.get("npi"))
    ):
        return
    kinds = {s.strip().upper() for s in row.get("facility_type") or []}
    kind = next((label for k, label in CATEGORIES.items() if k in kinds), None)
    name = (row.get("facility_name") or "").strip()
    if not kind or not name or kinds.intersection(RETAIL_TYPES):
        return
    for address in row.get("addresses") or []:
        state = address.get("state")
        z = str(address.get("zip"))[:5]
        county = postal.get((state, z))
        street = " ".join(
            (address.get(k) or "").strip() for k in ("address", "address_2")
        ).strip()
        if not county or not street:
            continue
        year, ids, suffix = catalogs[county]
        matches = {
            p["plan_id"] + suffix
            for p in row.get("plans") or []
            if p.get("plan_id") in ids
            and (year in (p.get("years") or []) or str(year) in (p.get("years") or []))
        }
        if not matches:
            continue
        city = (address.get("city") or "").strip()
        phone = re.sub(r"\D", "", str(address.get("phone") or ""))
        if len(phone) == 11 and phone.startswith("1"):
            phone = phone[1:]
        yield (
            county,
            (kind, name, street, city, z),
            phone if len(phone) == 10 else "",
            matches,
        )


def extract(files, postal, catalogs, pharmacies):
    rows = []
    for file in files:
        generic = any(
            filename(file.parent, u).stem == file.name.split(".")[0]
            for u in GENERIC_SITES
        )
        with gzip.open(file) if file.suffix == ".gz" else file.open("rb") as stream:
            for row in ijson.items(stream, "item"):
                if (
                    generic
                    and row.get("facility_type") == ["FACILITY"]
                    and str(row.get("npi")) in pharmacies
                ):
                    continue
                rows.extend(listings(row, postal, catalogs))
    return rows


def build(cache, raw, out, workers):
    catalogs = {}
    states = {}
    for path in sorted((US / "data").glob("??.json")):
        current = US / "data" / (path.stem + "27")
        for county, (_, _, key) in json.loads(path.read_bytes()).items():
            file = (
                current / (county + ".json")
                if current.is_dir()
                else path.parent / path.stem / (key + ".json")
            )
            data = json.loads(file.read_bytes())
            catalogs[county] = (
                data["year"],
                {p["id"] for p in data["plans"]},
                "@27" if current.is_dir() else "",
            )
            states[county] = path.stem
    postal, centers = zip_info(cache, raw, states)
    with (cache / "pharmacies.csv").open() as f:
        pharmacies = {row[-1] for row in csv.reader(f)}
    local = defaultdict(dict)
    files = [
        file if file.exists() else file.with_suffix(".json.gz")
        for file in inputs(cache)
    ]
    files.sort(key=lambda f: f.stat().st_size, reverse=True)
    # Parse independent feeds in parallel, and merge in a stable order.
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = [
            pool.submit(extract, files[i::workers], postal, catalogs, pharmacies)
            for i in range(workers)
        ]
        for job in jobs:
            for county, site, phone, plans in job.result():
                phones, matched = local[county].setdefault(site, (set(), set()))
                if phone:
                    phones.add(phone)
                matched.update(plans)
    if not local:
        raise ValueError("Empty facility directories")
    for county, entries in sorted(local.items()):
        groups = {}
        sites = []
        for site, (phones, ids) in sorted(entries.items()):
            group = groups.setdefault(tuple(sorted(ids)), len(groups))
            sites.append([*site, next(iter(phones)) if len(phones) == 1 else "", group])
        save(
            out / county / "facilities.json",
            {
                "year": catalogs[county][0],
                "sites": sites,
                "matches": list(groups),
                "points": {z: centers[z] for z in sorted({s[4] for s in sites})},
            },
        )
    (out / "facilities.mjs").write_text(
        "export default new Set("
        + json.dumps(sorted(local), separators=(",", ":"))
        + ");\n"
    )
    for stale in out.glob("[0-9][0-9][0-9][0-9][0-9]/facilities.json"):
        if stale.parent.name not in local:
            stale.unlink()
    print(len(local), "counties", sum(map(len, local.values())), "facility listings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--out", type=Path, default=US / "places")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda u: download(args.cache / "networks", u), EXTRA))
    build(args.cache, args.raw or args.cache, args.out, args.workers)

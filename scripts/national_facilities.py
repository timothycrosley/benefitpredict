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
from national_clinicians import (
    FLORIDA_MEDICAL,
    GHC,
    OSCAR,
    SHARED_MEDICAL,
    URLS,
    hcsc_sources,
)
from national_pharmacies import GENERIC_SITES, RETAIL_TYPES
from national_places import US, save, zip_info
from national_rx import download, filename

GROUPS = (
    Path(__file__).with_name("national_groups.txt").read_text().splitlines()
    + SHARED_MEDICAL
)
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
}.items():
    CATEGORIES.update(dict.fromkeys(names, label))


# Preserve specific existing classifications before trying alternate
# issuer terms. Broad facility labels should have the lowest priority.
for label, names in {
    "Hospital": [
        "GENERAL ACUTE CARE HOSPITAL (CRITICAL ACCESS)",
        "HOSPITAL/CRITICAL ACCESS",
        "HOSPITAL, REGULAR GENERAL",
        "HOSPITAL-GENERAL ACUTE",
        "CRITICAL ACCESS HOSPITAL (UB)",
        "RURAL ACUTE CARE HOSPITAL",
        "GENERAL ACUTE CARE HOSPITAL (CHILDREN)",
        "HOSPITALS - GENERAL ACUTE CARE HOSPITAL, CRITICAL ACCESS",
        "ACUTE HOSPITAL",
        "GENERAL HOSPITAL",
        "GENERAL HOSPITAL W MH",
        "GENERAL HOSPITAL W MH/SA",
        "HOSPITAL/ACUTE CARE",
        "PEDIATRIC HOSPITAL",
    ],
    "Psychiatric hospital": [
        "PSYCHIATRIC HOSPITAL W SA",
        "PSYCHIATRIC / BEHAVIORAL HEALTH HOSPITAL",
        "HOSPITALS, BEHAVIORAL HEALTH",
        "MENTAL HEALTH HOSPITAL",
    ],
    "Inpatient psychiatry": ["INPATIENT HOSPITAL PSYCH", "PSYCHIATRIC HOSPITAL UNIT"],
    "Surgery center": [
        "SURGERY CENTER",
        "FREE STANDING SURG CTR",
        "AMBULATORY SURGERY FACILITY",
        "AMBULATORY SURGERY CENTERS",
        "AMBULATORY SURGICAL",
    ],
    "Urgent care": [
        "URGENT CARE CLINIC/CENTER",
        "URGENT CARE CLINIC",
        "URGENT CARE CENTER (HCFA)",
    ],
    "Imaging center": [
        "X-RAY/RADIOLOGY CENTER",
        "DIAGNOSTIC RADIOLOGY CENTER",
        "MAGNETIC RESONANCE IMAGING CENTER (MRI)",
        "IMAGING FACILITY",
    ],
    "Imaging": [
        "RADIOLOGY",
        "DIAGNOSTIC RADIOLOGY",
        "DIAGNOSTIC IMAGING",
        "IMAGING",
        "DIAGNOSTIC IMAGING/OUTPATIENT-NON-HOSPITAL",
    ],
    "Mammography": [
        "MAMMOGRAPHY",
        "MAMMOGRAMS",
        "RADIOLOGY - MAMMOGRAPHY",
        "MAMMOGRAPHY SCREENING CENTERS",
        "MAMMOGRAPHY CENTERS",
    ],
    "Lab": [
        "LABORATORY (HCFA)",
        "LAB - INDEPENDENT",
        "CLINICAL MEDICAL LABORATORY",
        "PHYSIOLOGICAL LABORATORY",
        "LABORATORY / PATHOLOGY",
        "LABORATORY SERVICES",
        "LABORATORY- CLINICAL",
        "OUTPATIENT SERVICES - LABORATORY",
        "LABORATORY DRAW STATIONS",
    ],
    "Diagnostic testing": [
        "DIAGNOSTIC TESTING FACILITY",
        "DIAGNOSTIC CENTER",
        "INDEPENDENT DIAGNOSTIC TESTING FACILITY",
        "DIAG IMAGING/TESTING CENTER (HCFA)",
        "LABORATORY/DIAGNOSTIC",
    ],
    "Sleep study center": ["SLEEP STUDY CENTER"],
    "Cardiac testing": ["CARDIAC DIAGNOSTIC CENTER"],
    "Endoscopy": ["ENDOSCOPY CLINIC/CENTER"],
    "Birth center": ["BIRTHING CENTER"],
    "Dialysis": [
        "FREE STANDING DIALYSIS",
        "DIALYSIS - FREE STANDING",
        "DIALYSIS CLINIC",
        "END-STAGE RENAL DISEASE FACILITY",
    ],
    "Community health center": [
        "ESSENTIAL PROVIDER - FEDERALLY QUALIFIED HEALTH CENTER (FQHC)",
        "FEDERAL QUALIFIED HEALTH CENTER",
        "COMMUNITY/RURAL HEALTH CENTER",
    ],
    "Rural health clinic": [
        "AMBULATORY HEALTH CARE FACILITIES - RURAL HEALTH",
        "RURAL HEALTH CLINIC, HOSPITAL BASED RHC",
    ],
    "Clinic": [
        "CLINICS",
        "CONVENIENCE CLINIC",
        "INTEGRATED CLINICS",
        "AMBULATORY HEALTH CARE FACILITIES",
        "AMBULATORY HEALTH CARE FACILITY",
    ],
    "Specialty clinic": ["CLINICS - SPECIALTY CARE"],
    "Medical practice": [
        "PRACTITIONERS / CLINICS - MEDICAL",
        "GROUP/MULTI-SPECIALTY",
        "MULTI-SPECIALTY",
        "MULTI-SPECIALTY CLINIC",
    ],
    "Eye clinic": ["EYE CLINIC"],
    "Behavioral health": [
        "BEHAVIORAL HEALTH",
        "PRACTITIONERS / CLINICS - MENTAL HEALTH",
        "ALLIED - BEHAVIORAL HEALTH PRACTICE",
        "COMMUNITY/BEHAVIORAL HEALTH",
        "MENTAL HEALTH (INCLUDING COMMUNITY MENTAL HEALTH CENTER)",
        "MENTAL HEALTH FACILITY",
        "MENTAL HEALTH",
        "BEHAVIORAL HEALTH PRACTICE",
    ],
    "Outpatient behavioral health": [
        "BEHAVIORAL HEALTH, OUTPATIENT",
        "BEHAVIORAL HEALTH OUTPATIENT CLINIC",
    ],
    "Substance use treatment": [
        "SUBSTANCE ABUSE",
        "SUBSTANCE ABUSE FACILITY",
        "OUTPATIENT SUBSTANCE ABUSE",
        "SUBSTANCE ABUSE OP ONLY",
        "CHEMICAL DEPENDENCY",
        "BEHAVIORAL - ALCOHOL/DRUG TREATMENT",
        "ALCOHOL/DRUG REHAB CTR (CDU)",
        "SUBSTANCE ABUSE DISORDER REHABILITATION FACILITY",
        "ADDICTION TREATMENT FACILITY",
        "HOSPITAL BASED SUBSTANCE ABUSE",
    ],
    "Residential treatment": [
        "RESIDENTIAL TREATMENT CENTER",
        "RESIDEN TRTMNT CNTR",
        "BEHAVIORAL HEALTH RESIDENTIAL FACILITY",
        "SA RESIDENTIAL FACILITY",
    ],
    "Physical therapy": [
        "PHYSICAL THERAPY",
        "PHYSICAL THERAPY CLINIC",
        "PHYSICAL THERAPY & REHABILITATION SERVICE",
        "PHYSICAL THERAPY FACILITY",
    ],
    "Occupational therapy": ["OCCUPATIONAL THERAPY", "OCCUPATIONAL THERAPY FACILITY"],
    "Speech therapy": [
        "SPEECH THERAPY",
        "SPEECH LANGUAGE PATHOLOGY",
        "SPEECH PATHOLOGY FACILITY",
    ],
    "Chiropractic": ["CHIROPRACTIC", "CHIROPRACTIC CLINIC"],
    "Rehabilitation": [
        "REHABILITATION CENTER",
        "AMBULATORY HEALTH CARE FACILITIES - REHABILITATION, COMPREHENSIVE OUTPATIENT REHABILITATION FACILITY",
        "PHYSICAL DISABILITY REHAB",
        "REHABILITATION SERVICES",
    ],
    "Rehabilitation hospital": [
        "REHABILITATION HOSPITAL",
        "HOSPITALS - REHABILITATION HOSPITAL",
        "INPATIENT REHABILITATION HOSPITAL",
    ],
    "Skilled nursing": [
        "ECF/SNF",
        "SKILLED NURSING FAC.",
        "SKILLED NURSING FACILITIES",
        "SKILLED NURSING FACILITY (UB)",
    ],
    "Long-term acute care": ["LONG TERM ACUTE CARE", "LONG TERM ACUTE CARE FACILITY"],
    "Long-term care": ["LONG-TERM CARE FACILITY", "LONG TERM CARE HOSPITAL"],
    "Hospice": ["HOSPICE CENTER", "HOSPICE CARE, COMMUNITY BASED"],
    "Home infusion": [
        "HOME INFUSION/IV THERAPY",
        "HOME INFUSION THERAPY",
        "HOME INFUSION CARE",
        "HOME INFUSION",
    ],
    "Medical equipment": [
        "DME SUPPLIERS-PRACTICE",
        "DME SUPPLIER (HCFA)",
        "DURABLE MEDICAL EQUIPMENT & MEDICAL SUPPLIES",
        "DURABLE MEDICAL EQUIPMENT  AND  MEDICAL SUPPLIES (DME)",
        "CUSTOMIZED EQUIPMENT (DME)",
        "HOME MEDICAL SUPPLIES / DURABLE MEDICAL EQUIPMENT (DME)",
    ],
    "Orthotics and prosthetics": [
        "DURABLE MEDICAL EQUIPMENT ORTHOTICS/PROSTHETICS",
        "PROSTHETIC/ORTHOTIC SUPPLIER",
        "PROSTHETICS AND ORTHOTICS",
        "PROSTHETIC/ORTHOTIC SERVICES",
        "ORTHOTICS PROSTHETICS",
        "ORTHOTICS/PROSTHETICS",
    ],
    "Oxygen equipment": ["OXYGEN EQUIPMENT & SUPPLIES"],
}.items():
    CATEGORIES.update(dict.fromkeys(names, label))
CATEGORIES.update(
    dict.fromkeys(
        ("HOSPITALS AND FACILITIES", "INSTITUTION", "FACILITY"), "Other facility"
    )
)


# A service-area ZIP, virtual appointment or mailbox cannot establish
# an office location. Keep these plan listings out of spatial results.
def mappable(street):
    return bool(re.search(r"\d|^ONE\b", street, re.IGNORECASE)) and not re.search(
        r"^(?:SERVING|SERVICING|SEVICING|SERVICE |P\.? ?O\.? BOX|\d+ TELEHEALTH\b)|\b(?:VIRTUAL VISIT ONLY|TELEHEALTH ONLY|TELEMEDICINE PROVIDER|MOBILE PROVIDER)\b",
        street,
        re.IGNORECASE,
    )


def group_inputs(cache):
    # Mixed files are already fetched for the clinician step.
    for url in GROUPS:
        yield filename(cache / ("providers" if url in URLS else "networks"), url)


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


# Oscar lists multiple specialties per site. GHC sometimes puts the
# services in a single comma-separated entry. Keep explicit hospital and
# urgent care labels ahead of more general clinic descriptions.
OSCAR_TYPES = {
    "MEDICAL EQUIPMENT STORE": "Medical equipment",
    "PHYSICAL THERAPY OFFICE": "Physical therapy",
    "OCCUPATIONAL THERAPY CENTER": "Occupational therapy",
    "HOME INFUSION SERVICE": "Home infusion",
    "HOME HEALTH CARE ORGANIZATION": "Home health",
    "SLEEP MEDICINE CENTER": "Sleep center",
    "PEDIATRICS OFFICE": "Pediatrics",
    "INTERNAL MEDICINE OFFICE": "Internal medicine",
    "OBGYN (OBSTETRICS & GYNECOLOGY) PRACTICE": "Obstetrics and gynecology",
    "RHEUMATOLOGY PRACTICE": "Rheumatology",
    "ALCOHOL & SUBSTANCE ABUSE CLINIC": "Substance use treatment",
    "EMERGENCY ROOM": "Emergency room",
    "HEARING CENTER": "Hearing care",
    "NEUROLOGY CENTER": "Neurology",
    "CARDIOLOGY CENTER": "Cardiology",
    "ALLERGY CENTER": "Allergy clinic",
    "GASTROENTEROLOGY SERVICE": "Gastroenterology",
    "MEDICAL CLINIC": "Clinic",
}
GHC_TYPES = {
    "PRIMARY CARE CLINIC": "Primary care clinic",
    "SPECIALTY CLINIC": "Specialty clinic",
    "BEHAVIORAL HEALTH PRACTICE": "Mental health clinic",
}
# The CO-OP identifies facilities explicitly but publishes a blank subtype.
COOP_TYPES = {"": "Other facility"}
FEED_TYPES = {
    filename(Path("."), u).stem: OSCAR_TYPES if u.startswith(OSCAR) else GHC_TYPES
    for u in URLS
    if u.startswith((OSCAR, GHC))
}
FEED_TYPES.update(
    {
        filename(Path("."), u).stem: COOP_TYPES
        for u in URLS
        if u.startswith("https://rmm.mhc.coop/plans_providers/")
    }
)


def listings(row, postal, catalogs, *, groups=False, florida=False, extra_types=None):
    expected = "GROUP" if groups else "FACILITY"
    if row.get("type") != expected or not re.fullmatch(r"\d{10}", str(row.get("npi"))):
        return
    kinds = {s.strip().upper() for s in row.get("facility_type") or []}
    if extra_types is GHC_TYPES:
        kinds = {part.strip() for kind in kinds for part in kind.split(",")}
        if "TELEHEALTH ONLY PRACTICE" in kinds:
            return
    if kinds.intersection(
        {
            "NON-PLN BC PROV",
            "NON MEMBER ACUTE CARE",
            "RENAL DIALYSIS - NON CONTRACTING",
            "PHARMACY - RETAIL",
        }
    ):
        return
    kind = (
        "Practice group"
        if groups
        else next((label for k, label in CATEGORIES.items() if k in kinds), None)
    )
    if extra_types and not kind:
        kind = next((label for key, label in extra_types.items() if key in kinds), None)
    if florida and not groups:
        kind = next(
            (label for code, label in FLORIDA_TYPES.items() if code in kinds),
            "Other facility",
        )
    name = (row.get("group_name" if groups else "facility_name") or "").strip()
    if not kind or not name or kinds.intersection(RETAIL_TYPES):
        return
    for address in row.get("addresses") or []:
        state = address.get("state")
        z = str(address.get("zip"))[:5]
        county = postal.get((state, z))
        street = " ".join(
            (address.get(k) or "").strip()
            for k in (
                "address",
                "address1"
                if address.get("address1")
                and (
                    groups
                    or state in {"IL", "MT", "OK", "TX"}
                    and not address.get("address_2")
                )
                else "address_2",
            )
        ).strip()
        if not county or not street or street.startswith("Retrieving data."):
            continue
        # Some group feeds put booking instructions in place of a street.
        # A service-area ZIP alone is not evidence of a local office.
        if groups and (
            not re.search(
                r"\d|^ONE\b", (address.get("address") or "").strip(), re.IGNORECASE
            )
            or re.search(
                r"\b(?:TELEHEALTH|TELEMEDICINE|VIRTUAL SERVICES ONLY|MOBILE PROVIDER)\b|^P\.? ?O\.? BOX\b",
                street,
                re.IGNORECASE,
            )
        ):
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


AVERA_FILES = {
    filename(Path("."), u).stem
    for u in URLS
    if u.startswith("https://www.ahsecure.net/CMS/")
}
# These codes are local to Florida Blue. Leave unclassified offices generic
# and keep infusion listings separate from retail pharmacies.
FLORIDA_FILES = {filename(Path("."), url).stem for url in FLORIDA_MEDICAL}
FLORIDA_TYPES = {
    "ACH": "Hospital",
    "CH": "Hospital",
    "SHOSP": "Hospital",
    "ASC": "Surgery center",
    "UCC": "Urgent care",
    "LAB": "Lab",
    "XRAY": "Imaging center",
    "DME": "Medical equipment",
    "SNF": "Skilled nursing",
    "HHA": "Home health",
    "HSPC": "Hospice",
    "RH": "Rehabilitation hospital",
    "RF": "Rehabilitation",
    "CORF": "Rehabilitation",
    "LTAC": "Long-term acute care",
    "PTC": "Physical therapy",
    "DC": "Dialysis",
    "SC": "Sleep center",
    "RXINF": "Home infusion",
    "BC": "Birth center",
    "ACU": "Acupuncture",
}


def extract(files, postal, catalogs, pharmacies, groups=False):
    rows = []
    for file in files:
        extra_types = FEED_TYPES.get(file.name.split(".")[0])
        avera = file.name.split(".")[0] in AVERA_FILES
        florida = file.name.split(".")[0] in FLORIDA_FILES
        generic = any(
            filename(file.parent, u).stem == file.name.split(".")[0]
            for u in GENERIC_SITES
        )
        with gzip.open(file) if file.suffix == ".gz" else file.open("rb") as stream:
            for row in ijson.items(stream, "item"):
                # Avera repeats a whole system's addresses under unrelated
                # facility names. Only a single address identifies the site.
                if avera and (
                    len(row.get("addresses") or []) != 1
                    or str(row.get("npi")) in pharmacies
                ):
                    continue
                if (
                    generic
                    and row.get("facility_type") == ["FACILITY"]
                    and str(row.get("npi")) in pharmacies
                ):
                    continue
                if extra_types is COOP_TYPES and (
                    str(row.get("npi")) in pharmacies
                    or "PHARMACY" in str(row.get("facility_name")).upper()
                ):
                    continue
                if groups and str(row.get("npi")) in pharmacies:
                    continue
                rows.extend(
                    listings(
                        row,
                        postal,
                        catalogs,
                        groups=groups,
                        florida=florida,
                        extra_types=extra_types,
                    )
                )
    return rows


def build(cache, raw, out, workers, *, groups=False):
    name = "groups" if groups else "facilities"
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
    sources = group_inputs(cache) if groups else inputs(cache)
    files = [
        file if file.exists() else file.with_suffix(".json.gz") for file in sources
    ]
    files.sort(key=lambda f: f.stat().st_size, reverse=True)
    # Parse independent feeds in parallel, and merge in a stable order.
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = [
            pool.submit(
                extract, files[i::workers], postal, catalogs, pharmacies, groups
            )
            for i in range(workers)
        ]
        for job in jobs:
            for county, site, phone, plans in job.result():
                phones, matched = local[county].setdefault(site, (set(), set()))
                if phone:
                    phones.add(phone)
                matched.update(plans)
    if not local:
        raise ValueError(f"Empty {name} directories")
    for county, entries in sorted(local.items()):
        match_ids = {}
        sites = []
        for site, (phones, ids) in sorted(entries.items()):
            group = match_ids.setdefault(tuple(sorted(ids)), len(match_ids))
            sites.append([*site, next(iter(phones)) if len(phones) == 1 else "", group])
        unmapped = [
            i for i, site in enumerate(sites) if not groups and not mappable(site[2])
        ]
        save(
            out / county / f"{name}.json",
            {
                "year": catalogs[county][0],
                "sites": sites,
                **({"unmapped": unmapped} if unmapped else {}),
                "matches": list(match_ids),
                "points": {z: centers[z] for z in sorted({s[4] for s in sites})},
            },
        )
    (out / f"{name}.mjs").write_text(
        "export default new Set("
        + json.dumps(sorted(local), separators=(",", ":"))
        + ");\n"
    )
    for stale in out.glob(f"[0-9][0-9][0-9][0-9][0-9]/{name}.json"):
        if stale.parent.name not in local:
            stale.unlink()
    print(len(local), "counties", sum(map(len, local.values())), name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--out", type=Path, default=US / "places")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--groups", action="store_true")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        hcsc_sources(
            args.cache,
            category="GROUP" if args.groups else "FACILITY",
            roster=GROUPS if args.groups else EXTRA,
        )
        with ThreadPoolExecutor(4) as pool:
            list(
                pool.map(
                    lambda u: download(args.cache / "networks", u),
                    [u for u in GROUPS if u not in URLS] if args.groups else EXTRA,
                )
            )
    build(
        args.cache, args.raw or args.cache, args.out, args.workers, groups=args.groups
    )

"""Replay bounded MUSC HPT evidence without treating a sample as a complete schedule."""

import csv
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_brookdale import BASKET, PINS
from scripts.discovery_enrollments import query
from scripts.discovery_rates import digest, require

D = Path("build/discovery-sc-26065")
AUDIT = Path("build/discovery-sc-tn/audit.json")
MANIFEST = "3b49961a5f34146f8dab9fcd1377732f81325ef67236c04d83e2e6468bbde520"
PRIOR = "28b6f7dee45c4710cbffe1138566ecce691286c8797931d0d96c3527bb870ef6"
SITE = {
    "kershaw": (
        "45055",
        "420048",
        "1315 Roberts Street, Camden, SC 29020",
        "1487220307|1306416680",
    ),
    "chester": (
        "45023",
        "420019",
        "1 Medical Park Drive, Chester, SC 29706",
        "1558937474",
    ),
}
ORG = "MEDICAL UNIVERSITY HOSPITAL AUTHORITY"


def cents(r):
    if (
        len(r) != 27
        or r[2] != "HCPCS"
        or not re.fullmatch("[0-9]{5}", r[1])
        or any(r[3:7] + r[9:12] + r[17:23])
        or r[7:9] != ["facility", "outpatient"]
        or r[23] != "fee schedule"
        or r[26]
    ):
        return None
    if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", r[i]) for i in (16, 24, 25)):
        return None
    v = Decimal(r[16])
    if not 1 <= v <= 250000 or not Decimal(r[24]) <= v <= Decimal(r[25]):
        return None
    return int(v * 100)


def read(key):
    return json.loads((D / (key + ".json")).read_bytes())


def identity():
    checks = {
        "1487220307": ("1315 ROBERTS ST", "CAMDEN", "282N00000X", "420048"),
        "1306416680": ("1315 ROBERTS ST", "CAMDEN", "283Q00000X", "42S048"),
        "1558937474": ("2435 FOREST DR", "COLUMBIA", "282N00000X", None),
    }
    urls = {k: query(k)[2] for k in [*checks, "420048", "420019"]}
    for npi, (address, city, tax, ccn) in checks.items():
        urls["NPPES-" + npi] = (
            "https://npiregistry.cms.hhs.gov/api/?version=2.1&number=" + npi
        )
        (r,) = read("NPPES-" + npi)["results"]
        (a,) = [a for a in r["addresses"] if a["address_purpose"] == "LOCATION"]
        require(
            r["number"] == npi
            and r["enumeration_type"] == "NPI-2"
            and r["basic"]["status"] == "A"
            and r["basic"]["organization_name"] == ORG
            and a["address_1"] == address
            and a["city"] == city
            and a["state"] == "SC"
            and [t["code"] for t in r["taxonomies"] if t["primary"]] == [tax],
            "NPPES",
        )
        if not ccn:
            require(read(npi) == [], "Changed Chester")
            continue
        (e,) = read(npi)
        require(
            e["NPI"] == npi
            and e["ORGANIZATION NAME"] == ORG
            and e["CCN"] == ccn
            and e["ADDRESS LINE 1"] == address
            and not e["ADDRESS LINE 2"]
            and e["STATE"] == "SC"
            and e["CITY"] == city
            and e["ZIP CODE"].startswith("29020"),
            "CMS enrollment",
        )
    (primary,) = read("420048")
    require(
        read("420048") == read("1487220307")
        and primary["DOING BUSINESS AS NAME"] == "KERSHAW MEDICAL CENTER"
        and primary["PRACTICE LOCATION TYPE"] == "MAIN/PRIMARY HOSPITAL LOCATION"
        and primary["SUBGROUP - ACUTE CARE"] == "Y"
        and read("1306416680")[0]["PRACTICE LOCATION TYPE"]
        == "HOSPITAL PSYCHIATRIC UNIT",
        "Main versus psychiatric",
    )
    (other,) = read("420019")
    require(
        other["NPI"] == "1437622933"
        and other["CCN"] == "420019"
        and other["ADDRESS LINE 1"] == "1 MEDICAL PARK DR",
        "Chester mismatch",
    )
    return urls


def sample(key, basket):
    county, ccn, address, npis = SITE[key]
    prefix = (D / (key + ".bin")).read_bytes().decode("utf-8-sig").splitlines()
    reader = csv.reader(prefix)
    next(reader)
    head = next(reader)
    fields = next(reader)
    require(
        head[1:3] == ["2026-04-01", "3.0.0"]
        and head[4:6] == [address, npis]
        and fields[7:9] == ["billing_class", "setting"]
        and fields[14:17]
        == ["payer_name", "plan_name", "standard_charge|negotiated_dollar"],
        "Hospital identity",
    )
    refs = []
    rows = defaultdict(list)
    clipped = set()
    for p in sorted(D.glob(key + "*.info")):
        url, stamp = p.read_text().splitlines()
        status, size, unit, span, etag = stamp.split()
        start, end, total = map(int, re.split("[-/]", span))
        if not refs:
            ref = (url, total, etag)
            require(
                start == 0 and url in (D / "muschealth.org.txt").read_text(),
                "Declaration",
            )
        raw = p.with_suffix(".bin").read_bytes()
        require(
            (url, total, etag) == ref
            and status == "206"
            and unit == "bytes"
            and start == int(p.stem[len(key) :] or "0")
            and len(raw) == int(size) == end - start + 1,
            "Changed range",
        )
        refs.append([p.stem, start, end])
        if start == 0:
            continue
        complete = raw.split(b"\n")[1:-1]
        items = [
            next(csv.reader([line.decode("utf-8")], strict=True)) for line in complete
        ]
        require(all(len(r) == 27 for r in items), "CSV shape")
        clipped.update((items[0][1], items[-1][1]))
        for line, r in enumerate(items, 2):
            if (r[14].lower(), r[15].lower()) == (
                "bcbs",
                "blueessentials exchange",
            ) and r[2] == "HCPCS":
                rows[r[1]].append([p.stem, line, cents(r)])
    eligible = {
        c: rr[0]
        for c, rr in rows.items()
        if c not in clipped and len(rr) == 1 and rr[0][2] is not None
    }
    return {
        "county": county,
        "ccn_target": ccn,
        "url": ref[0],
        "length": ref[1],
        "etag": ref[2],
        "ranges": refs,
        "address": address,
        "header_npis": npis.split("|"),
        "observations": eligible,
        "basket": sorted(basket & eligible.keys()),
    }


def run():
    require(
        digest(D / "sources.json") == MANIFEST
        and digest(AUDIT) == PRIOR
        and digest(BASKET) == PINS[BASKET],
        "Manifest changed",
    )
    for k, v in read("sources").items():
        require(digest(D / k) == v, "Input changed")
    issuer = json.loads(AUDIT.read_bytes())
    plans = {
        k: v
        for k, v in issuer["plans"].items()
        if v["network"] == "SCN001" and v["name"].startswith("BlueEssentials ")
    }
    require(
        len(plans) == 11
        and all(
            v["exchange"] == "Both"
            and v["tic_basis"] == "exact"
            and "01" in v["variants"]
            for v in plans.values()
        ),
        "Design linkage",
    )
    for county, *_ in SITE.values():
        require(
            {
                r["plan_id"]
                for r in issuer["offerings"]
                if r["county"] == county
                and r["plan_id"] in plans
                and r["prior_basket"] == 0
            }
            == plans.keys(),
            "County coverage",
        )
    insurance = (D / "insurance.html").read_text()
    require(
        "<li>Blue Essentials</li>" in insurance.split("Marketplace Plans", 1)[1][:1500],
        "MUSC Marketplace",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "40MB", "temp_directory": ""}
    ) as db:
        basket = {x for (x,) in db.execute(f"select code from '{BASKET}'").fetchall()}
    return {
        "date": "2026-12-25",
        "source_pin": MANIFEST,
        "prior_pin": PRIOR,
        "issuer": issuer["sources"]["SC"],
        "basket_sha": PINS[BASKET],
        "enrollment": identity(),
        "locations": {k: sample(k, basket) for k in SITE},
        "plans": plans,
        "system": "https://muschealth.org/patients-visitors/billing/insurance",
        "locator": "https://muschealth.org/cms-hpt.txt",
        "scope": "April 1 2026 partial HPT. Case-insensitive exact BCBS BlueEssentials Exchange. Facility outpatient HCPCS fee schedule, no modifiers, algorithms, notes, conflicting or boundary codes in sample. Values [range, physical line including opening fragment, cents]. No global uniqueness, service volume or contract dates. No professional or total claims. Three BlueConnect designs excluded. System participation only. No plan-level 2027 rates.",
        "kershaw": "Hospital observation only. CMS main 1487220307, psychiatric 1306416680 excluded. Neither NPI assigned per row.",
        "chester": "Hold all. Header 1558937474 registry Columbia, no CMS enrollment by NPI. CCN 420019 references 1437622933 instead.",
        "direct_added": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

"""Check Missouri UHC raw billing names and geographic leads. No price imports."""

import csv
import gzip
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import ADMIT, REG, REPORT, ROOT

SHA = "e8accb28d01207bdb261ce6766dfa7e766601f419d52488391e20ae012249dc6"
SRC = ADMIT / SHA
PREFIX = "45a8ee6792ca1cf0ed13df49b2188227d9b334271eed994596771ba2cf111e51"
LOCAL = Path("build/discovery-uhcmo")
HOSPITAL = REPORT / "admission-links-3i9iwul7/hospitals" / (SHA + ".parquet")
DIRECTORY = REPORT / "facility-directory-jqhgoes4/MO.parquet"
CMS = ROOT / "raw/national-coverage/cms/d3bf87c5505155f549d603688414f3c6.csv"
SOURCES = {
    "registry.json": "https://npiregistry.cms.hhs.gov/api/?version=2.1&number=1912948308",
    "hedrick.html": "https://www.saintlukeskc.org/locations/hedrick-medical-center",
    "hpt.txt": "https://www.saintlukeskc.org/cms-hpt.txt",
}
PINS = {
    SRC
    / "audit.json": "a19c03a01c92c9caea2c5e45e6853a40a58bd18efb96ff0a26cc880431306881",
    HOSPITAL: "549c3d1bde64cc8f37de5796adcb355a30df850ae78a3de58dc0eba010d3b8a3",
    DIRECTORY: "28174bafb3577e18de867a30bc0d94162b630a9a045f279200e4eb8794e2a4be",
    CMS: "ff2a82a7149975fb86348e7f901aa3bcd9f3701e8b0ecd0ab34702df193ff559",
    LOCAL
    / "registry.json": "ab24dcf3a5a409661a9040dcea1949685b249b9f2e36b971e3f97d442d413c0d",
    LOCAL
    / "hedrick.html": "3e15eca1bc30dc5bf4640afcbe0f1466ba8336c1381bc8bb9b34b93681728043",
    LOCAL
    / "hpt.txt": "77039000593cc4d51f612bf3b2d61b54619c927c8c9d25faa0cbdc77d5dce942",
}
NPI = "1912948308"
LEGAL = "SAINT LUKES HOSPITAL OF CHILLICOTHE"
DBA = "HEDRICK MEDICAL CENTER"


def geography():
    [r] = json.loads((LOCAL / "registry.json").read_bytes())["results"]
    [a] = [x for x in r["addresses"] if x["address_purpose"] == "LOCATION"]
    require(
        r["number"] == NPI
        and r["enumeration_type"] == "NPI-2"
        and r["basic"]["status"] == "A"
        and r["basic"]["organization_name"] == LEGAL
        and r["other_names"]
        == [{"code": "3", "organization_name": DBA, "type": "Doing Business As"}]
        and not r["practiceLocations"],
        "NPI mismatch",
    )
    with CMS.open(encoding="utf-8-sig") as f:
        [h] = [
            x
            for x in csv.DictReader(f)
            if x["State"] == "MO" and x["ZIP Code"] == "64601"
        ]
    require(
        a["city"] == h["City/Town"] == "CHILLICOTHE"
        and a["state"] == "MO"
        and a["postal_code"][:5] == "64601"
        and a["address_1"] == "2799 N WASHINGTON"
        and h["Address"] == "2799 NORTH WASHINGTON STREET"
        and h["Facility Name"] == DBA
        and h["County/Parish"] == "LIVINGSTON"
        and h["Facility ID"] == "261321"
        and h["Telephone Number"] == "(660) 646-1480"
        and a["telephone_number"] == "660-646-1480"
        and json.loads(Path("site/us/data/MO.json").read_bytes())["29117"][0]
        == "Livingston County",
        "County mismatch",
    )
    site = (LOCAL / "hedrick.html").read_text()
    require(
        all(
            v in site
            for v in [
                "Hedrick Medical Center",
                "2799 N Washington St",
                "Chillicothe",
                "64601",
                "660-646-1480",
            ]
        ),
        "Hospital mismatch",
    )
    [block] = [
        b
        for b in (LOCAL / "hpt.txt").read_text().split("\n\n")
        if b.startswith("location-name: Hedrick Medical Center\n")
    ]
    require(
        "mrf-url: https://www.saintlukeskc.org/hpt/11/431735565_HedrickMedicalCenter_standardcharges.json"
        in block,
        "EIN mismatch",
    )
    return {
        "county": "29117",
        "ccn": "261321",
        "name": DBA,
        "street": h["Address"],
        "registry_street": a["address_1"],
        "city": a["city"],
        "postal": "64601",
        "ein": "431735565",
    }


def raw():
    with gzip.open(ROOT / "archive/blobs/e8" / (SHA + ".gz")) as f:
        b = f.read(2113703)
    require(hashlib.sha256(b).hexdigest() == PREFIX, "Disclosure drift")
    disclosure = json.loads(b.rstrip().removesuffix(b",") + b"}")
    require(disclosure["last_updated_on"] == "2026-12-01", "Disclosure date")
    rows = Counter()
    for g in disclosure["provider_references"]:
        require(g["network_name"] == ["Missouri Provider Network"], "Network drift")
        for p in g["provider_groups"]:
            t = p["tin"]
            for npi in p["npi"]:
                rows[g["provider_group_id"], t["business_name"], t["value"], npi] += 1
    return rows


def status(names, org, members, bills):
    if len(names) != 1:
        return "multiple labels"
    if names != {org}:
        return "name differs"
    if members != 1 or bills != 1:
        return "shared group or conflicting bills"
    return "exact name only"


def roster(audit):
    db = sqlite3.connect(f"file:{REPORT}/inventory.sqlite?mode=ro", uri=True, timeout=2)
    try:
        plans = {
            p for (p,) in db.execute("select plan from term_plan where sha=?", (SHA,))
        }
        routed = {
            p
            for (p,) in db.execute(
                "select plan from routes where plan glob '95426MO*' and url=? and basis='index product'",
                (audit["source"],),
            )
        }
        rows = db.execute(
            "select plan,county,current_services from current_basket where issuer='95426' and state='MO' and network='090460e274eb731cd8ab'"
        ).fetchall()
        empty = {c for p, c, n in rows if n == 0}
        require(
            len(plans) == 17
            and plans == routed == {p for p, c, n in rows}
            and len(rows) == len({(p, c) for p, c, n in rows}) == 1955
            and len(empty) == 102
            and sum(n == 0 for p, c, n in rows) == 1734
            and "29117" in empty,
            "Recheck active inventory",
        )
        return sorted(plans), sorted(empty)
    finally:
        db.close()


def run():
    require(all(digest(k) == v for k, v in PINS.items()), "Evidence drift")
    audit = json.loads((SRC / "audit.json").read_bytes())
    require(
        audit["digest"] == SHA
        and all(digest(SRC / k) == v for k, v in audit["hashes"].items()),
        "Admission drift",
    )
    plans, empty = roster(audit)
    geo = geography()
    d = duckdb.connect(
        config={"threads": 1, "memory_limit": "82MB", "max_temp_directory_size": "0B"}
    )
    for f in SRC.glob("*.parquet"):
        d.read_parquet(str(f)).create_view(f.stem)
    d.read_parquet(str(HOSPITAL)).create_view("prior")
    d.read_parquet(str(DIRECTORY)).create_view("directory")
    require(
        raw()
        == Counter(
            d.execute(
                "select provider_group_id,business_name,tin,npi from providers"
            ).fetchall()
        ),
        "Raw mismatch",
    )
    d.execute("""create view links as with prov as (
    select *,count(distinct npi) over(partition by provider_group_id) members,count(distinct tin) over(partition by npi) bills from providers)
    select *,right(billing_code,3) as drg from prov join rate_providers using(provider_group_id) join rates using(rate_group_id)""")
    require(
        d.execute(
            "select distinct billing_code_type,billing_class,negotiated_type,modifiers,setting,negotiation_arrangement,expiration_date,service_codes from links"
        ).fetchall()
        == [
            (
                "MS-DRG",
                "institutional",
                "negotiated",
                "",
                "inpatient",
                "ffs",
                "9999-12-31",
                "",
            )
        ],
        "Terms drift",
    )
    d.execute(
        f"""create temp table reg as select * from '{REG}' where state='MO' and kind='2' and npi in (select npi from links)"""
    )
    old = dict(d.execute("select distinct unnest(npis),county from prior").fetchall())
    directory = {
        n for (n,) in d.execute("select distinct npi from directory").fetchall()
    }
    names = defaultdict(set)
    for npi, name in d.execute(
        "select distinct npi,business_name from providers where npi in (select npi from reg)"
    ).fetchall():
        names[npi].add(name)
    profiles = {}
    for npi, org, county, city, postal, tax, bills, members in d.execute(
        """select npi,organization,county,city,postal,tax,bills,max(members) from reg join links using(npi) group by all"""
    ).fetchall():
        profiles[npi] = {
            "organization": org,
            "county": county,
            "prior_county": old.get(npi),
            "city": city,
            "postal": postal,
            "taxonomy": tax,
            "labels": sorted(names[npi]),
            "status": status(names[npi], org, members, bills),
            "in_prior_directory_matches": npi in directory,
            "groups": {},
        }
    for npi, g, tin, label, drg, rate in d.execute(
        "select npi,provider_group_id,tin,business_name,drg,negotiated_rate from links where npi in (select npi from reg) order by npi,provider_group_id,drg"
    ).fetchall():
        item = profiles[npi]["groups"].setdefault(
            g, {"ein": tin, "label": label, "drgs": []}
        )
        item["drgs"].append(drg)
        if profiles[npi]["status"] == "exact name only" and npi != "1558573410":
            require(
                rate > 0 and abs(rate * 100 - round(rate * 100)) < 0.00001, "Amount"
            )
            item.setdefault("cents", {})[drg] = round(rate * 100)
    require(
        len(old) == 18
        and len(profiles) == 33
        and old.keys() <= profiles.keys()
        and {n for n, r in profiles.items() if r["status"] == "exact name only"}
        == {NPI, "1003201955", "1558573410"}
        and not old.keys() & {NPI, "1003201955", "1558573410"},
        "Review names",
    )
    h = profiles[NPI]
    g = h["groups"][1399]
    require(
        h["organization"] == LEGAL
        and h["taxonomy"] == "282NC0060X"
        and h["city"] == geo["city"]
        and h["postal"] == geo["postal"]
        and h["county"] is None
        and len(h["groups"]) == 1
        and len(g["drgs"]) == len(g["cents"]) == 13
        and g["ein"] == geo["ein"]
        and g["cents"]["788"] == 788800
        and g["cents"]["807"] == 686300,
        "Chillicothe drift",
    )
    d.close()
    return {
        "reviewed": "2026-12-25",
        "source": audit,
        "raw_prefix_sha": PREFIX,
        "pins": {str(k): v for k, v in PINS.items()},
        "urls": SOURCES,
        "plans": plans,
        "empty_counties": empty,
        "profiles": profiles,
        "chillicothe": geo,
        "prices_added": 0,
        "limits": "Inferred product only. Directory extract is limited to earlier matching sites. No participation inference. Raw provider block checked independently. Rates rely on retained admission extract. No EIN-wide transfer or payment guarantee.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))

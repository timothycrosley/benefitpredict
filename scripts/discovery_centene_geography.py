"""Identify 2027 preferred locations at independently confirmed hospital streets."""

import argparse
import csv
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_centene_sites import DEST, FOLDERS, ZIP_SHA, zipareas
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_ga import EVIDENCE
from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys
from scripts.wa_storage import ROOT

REG = ROOT / "staging/national-providers-20261220/registry.parquet"
DIRECTORY = DEST / "ambetter-directory-dcj47l_y"
CENTENE = ROOT / "reports/national-coordination/discovery/centene-gaps-7nyodd77"
CMS = ROOT / "raw/national-coverage/cms/d3bf87c5505155f549d603688414f3c6.csv"
CMS_URL = "https://data.cms.gov/provider-data/dataset/xubh-q36u"
HOSP = DEST / "hospital-counties-vsna9bvi/matches.parquet"
PINS = {
    CENTENE
    / "manifest.json": "8ea42644a5ca30f25e3bf0e125d72c38706261339843fc1f047920b28941680b",
    CMS: "ff2a82a7149975fb86348e7f901aa3bcd9f3701e8b0ecd0ab34702df193ff559",
    HOSP: "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
    DIRECTORY / "evidence.json": EVIDENCE,
    REG: REGISTRY_SHA,
}
CONFIG = {
    "threads": 1,
    "memory_limit": "145MB",
    "temp_directory": "",
    "preserve_insertion_order": False,
}


def norm(v):
    return re.sub(r"[^A-Z0-9]", "", (v or "").upper())


def keys(state, postal, city, street):
    if (
        not city
        or not re.fullmatch(r"\d{5}", postal or "")
        or not re.match(r"^[0-9]", (street or "").strip())
    ):
        return ()
    return tuple((state, postal, norm(city), alias) for alias in street_keys(street))


def lookup(index, state, postal, city, street):
    records = set()
    for k in keys(state, postal, city, street):
        records.update(index.get(k, ()))
    if len({(c, ccn) for c, ccn, _ in records}) != 1:
        return None
    return min(records)


def locations(db):
    zips = zipareas()
    codes = defaultdict(set)
    for state in FOLDERS:
        data = json.loads(Path("site/us/data", state + ".json").read_bytes())
        for fips, row in data.items():
            codes[
                state,
                norm(re.sub(r" (County|Parish|Borough|Census Area)$", "", row[0])),
            ].add(fips)
    index = defaultdict(set)
    with CMS.open(encoding="utf-8-sig", newline="") as f:
        for a in csv.DictReader(f):
            st = a["State"]
            if st not in FOLDERS:
                continue
            postal = a["ZIP Code"]
            choices = codes[st, norm(a["County/Parish"])]
            if len(choices) != 1 or not choices <= zips.get(postal, set()):
                continue
            for k in keys(st, postal, a["City/Town"], a["Address"]):
                index[k].add((next(iter(choices)), a["Facility ID"], a["Address"]))
    published = defaultdict(set)
    for npi, st, postal, city, street, c, ccn, prior in db.execute(
        "from read_parquet(?)", [str(HOSP)]
    ).fetchall():
        if st not in FOLDERS or (prior and prior != c):
            continue
        for k in keys(st, postal, city, street):
            published[k].add((npi, c, ccn))
    return index, published


def confirmed(row, index, published):
    if row["kind"] != "FACILITY" or "HOSPITAL" not in (row["roles"] or []):
        return None
    args = [row[k] for k in ("state", "postal", "city", "street")]
    match = lookup(index, *args)
    if not match:
        return None
    county, ccn, street = match
    if county not in row["county_leads"]:
        return None
    if not any((row["npi"], county, ccn) in published.get(k, ()) for k in keys(*args)):
        return None
    return {**row, "county": county, "ccn": ccn, "cms_street": street}


def target_clinicians(db, index, scope):
    d = json.loads((DIRECTORY / "evidence.json").read_bytes())
    require(
        d["tier"] == "PREFERRED"
        and d["year"] == 2027
        and d["type"] == "INDIVIDUAL"
        and len(d["sources"]) == 64,
        "Directory scope",
    )
    require(
        all(digest(DIRECTORY / k) == v for k, v in d["files"].items()),
        "Directory changed",
    )
    members = defaultdict(set)
    for plan_set, pid in db.execute(
        "from read_parquet(?)", [str(DIRECTORY / "memberships.parquet")]
    ).fetchall():
        members[plan_set].add(pid)
    query = """select a.state,a.npi,a.city,a.postal,a.street,a.suite,a.as_of,a.accepting,a.plan_set,a.shard,r.county,r.tax
       from read_parquet(?) a left join (select * from read_parquet(?) where kind='1') r
       on r.state=a.state and r.npi=a.npi and r.postal=a.postal and upper(trim(r.city))=a.city
       where a.state in (from unnest(?)) order by all"""
    rows = db.execute(
        query, [str(DIRECTORY / "addresses.parquet"), str(REG), list(scope)]
    )
    while block := rows.fetchmany(1000):
        for (
            st,
            npi,
            city,
            postal,
            street,
            suite,
            day,
            accept,
            panel,
            shard,
            prior,
            tax,
        ) in block:
            result = lookup(index, st, postal, city, street)
            if not result:
                continue
            county, ccn, cms_street = result
            plans = sorted(members[panel].intersection(scope[st]["plans"]))
            if not plans or county not in scope[st]["counties"]:
                continue
            require(day.isoformat() == "2026-12-11", "Directory date drift")
            yield {
                "npi": npi,
                "state": st,
                "county": county,
                "ccn": ccn,
                "postal": postal,
                "city": city,
                "street": street,
                "cms_street": cms_street,
                "suite": suite,
                "as_of": str(day),
                "accepting": accept,
                "plans": plans,
                "shard": shard,
                "plan_set": panel,
                "year": 2027,
                "tier": "PREFERRED",
                "registry_city_postal": bool(tax),
                "registry_county": prior,
            }


def summarize(rows):
    result = {}
    for st in sorted(FOLDERS):
        items = [a for a in rows if a["state"] == st]
        result[st] = {
            "records": len(items),
            "npis": len({a["npi"] for a in items}),
            "counties": len({a["county"] for a in items}),
            "plan_counties": len({(p, a["county"]) for a in items for p in a["plans"]}),
        }
    return result


def build():
    require(all(digest(k) == v for k, v in PINS.items()), "Unreviewed source")
    proof = json.loads((CENTENE / "manifest.json").read_bytes())
    data = CENTENE / "sites.jsonl.gz"
    require(digest(data) == proof["subset_sha256"], "Projected directory changed")
    scope = proof["targets"]
    require(set(scope) == set(FOLDERS), "Unexpected states")
    with duckdb.connect(config=CONFIG) as db:
        index, published = locations(db)
        hospitals = []
        with gzip.open(data, "rb") as f:
            for line in f:
                row = json.loads(line)
                if loc := confirmed(row, index, published):
                    require(
                        loc["year"] == 2027
                        and loc["tier"] == "PREFERRED"
                        and loc["as_of"] == "2026-12-11",
                        "Check facility scope",
                    )
                    hospitals.append(loc)
        clinicians = list(target_clinicians(db, index, scope))
    return {
        "checked": "2026-12-25",
        "source": CMS_URL,
        "directory": proof["index_url"],
        "inputs": {str(k): v for k, v in PINS.items()},
        "zip_sha256": ZIP_SHA,
        "hospitals": hospitals,
        "clinicians": clinicians,
        "hospital_totals": summarize(hospitals),
        "clinician_totals": summarize(clinicians),
        "primary_city_zip": summarize(
            [
                a
                for a in clinicians
                if a["registry_city_postal"]
                and a["registry_county"] in (None, a["county"])
            ]
        ),
        "scope": "Street-level county evidence only. Hospital NPI separately confirmed against CMS-address and NPPES matches. An individual requires an independent 2027 preferred plan entry at the same street. No participation transfer, office setting inference or price. Hold ambiguous addresses and registry conflicts.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    out = build()
    with args.out.open("x") as f:
        json.dump(out, f, sort_keys=True, indent=2)
    print(
        digest(args.out),
        out["hospital_totals"],
        out["clinician_totals"],
        out["primary_city_zip"],
    )

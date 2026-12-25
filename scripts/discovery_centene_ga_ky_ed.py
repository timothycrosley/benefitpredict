"""Offline ED site review of prior GA/KY office pilot. No rate or participation transfer."""

import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_centene_ed import BASE, CMS, CONFIG, PINS, billing, same
from scripts.discovery_centene_geography import HOSP, norm
from scripts.discovery_centene_targets import ADDRESSES, DIR
from scripts.discovery_rates import digest, require

DAC_SHA = "b2bbb634f666da4aaa6be33c43eb815ac6b6dc8a52610d731edd72c3a28df11f"


def match_hospital(row, org):
    return (
        org["county"] in {fips for group in row["targets"].values() for fips in group}
        and org["previous"] in (None, "", org["county"])
        and row["registry_county"] in (None, org["county"])
        and same(row, org)
    )


def review(db):
    addr = DIR / "addresses.json.gz"
    dac = BASE / "ga-ky.json.gz"
    require(
        digest(addr) == ADDRESSES
        and digest(dac) == DAC_SHA
        and digest(CMS) == PINS[CMS]
        and digest(HOSP) == PINS[HOSP],
        "Site source drift",
    )
    data = json.loads(gzip.decompress(addr.read_bytes()))
    require(
        data["tier"] == "PREFERRED"
        and data["year"] == 2027
        and data["scope"] == "INDIVIDUAL",
        "Directory scope",
    )
    practices = json.loads(gzip.decompress(dac.read_bytes()))["rows"]["centene"]
    cm = defaultdict(list)
    codes = {}
    for state in ("GA", "KY"):
        areas = json.loads(Path("site/us/data", state + ".json").read_bytes())
        codes.update(
            {
                (state, norm(a[0].removesuffix(" County"))): county
                for county, a in areas.items()
            }
        )
    with CMS.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["State"] not in ("GA", "KY") or r["Emergency Services"] != "Yes":
                continue
            org = {
                "state": r["State"],
                "county": codes.get((r["State"], norm(r["County/Parish"]))),
                "postal": r["ZIP Code"],
                "city": r["City/Town"],
                "street": r["Address"],
                "ccn": r["Facility ID"],
                "previous": None,
            }
            cm[org["state"], org["postal"]].append(org)
    q = db.execute(
        "select * from read_parquet(?) where state in ('GA','KY')", [str(HOSP)]
    )
    fields = [k[0] for k in q.description]
    known = defaultdict(list)
    for t in q.fetchall():
        d = dict(zip(fields, t))
        known[d["ccn"]].append(d)
    totals = Counter()
    for row in data["sites"]:
        if "207P00000X" not in row["taxonomy"]:
            continue
        hospitals = [h for h in cm[row["state"], row["postal"]] if same(row, h)]
        if not hospitals:
            continue
        state = row["state"]
        totals[state, "at_ed"] += 1
        if len(hospitals) != 1 or not match_hospital(row, hospitals[0]):
            totals[state, "outside_or_ambiguous"] += 1
            continue
        if (
            row["as_of"] != "2026-12-11"
            or row["accepting"] != "accepting"
            or not row["registry_city_zip"]
        ):
            totals[state, "scope_hold"] += 1
            continue
        if not billing(row, practices):
            totals[state, "practice_hold"] += 1
            continue
        h = hospitals[0]
        options = {
            o["npi"]
            for o in known[h["ccn"]]
            if o["county"] == h["county"] and match_hospital(row, o)
        }
        totals[state, "potential_orgs"] += len(options)
        totals[state, "facility_participation_unverified"] += 1
    return totals


if __name__ == "__main__":
    with duckdb.connect(config=CONFIG) as db:
        print(review(db))

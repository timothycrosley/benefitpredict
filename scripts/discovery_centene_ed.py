"""Retained preferred hospital and clinician ED review. Aggregate output only."""

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import CMS, CONFIG, PINS, norm
from scripts.discovery_centene_office import DAC, TAX, suite
from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys

BASE = Path("build/discovery-census")
ACUTE = BASE / "centene-acute"
INPUTS = {
    "street.json": "e29323f637df5ee48ad56ae86285d0d32b4a227a4574104b53f24fa28372dfde",
    "centene_dac.json": DAC,
    "centene_tax.json": TAX,
    "centene_audit.json": "518ad678a50b0f6dba177325ccbcea2195121a1e12f1bf4f45c3b6c3d4cf24f1",
}
CODES = ["99282", "99283", "99284", "99285"]


def same(a, b):
    return (
        all(a[k] == b[k] for k in ("state", "postal"))
        and norm(a["city"]) == norm(b["city"])
        and bool(set(street_keys(a["street"])) & set(street_keys(b["street"])))
    )


def billing(a, rows):
    loc = [d for d in rows if d["npi"] == a["npi"] and same(a, d)]
    if any(d["suppressed_suite"] for d in loc):
        return None
    keys = {
        (norm(d["business"]), d["pac"], d["address_id"], d["specialty"])
        for d in loc
        if suite(d["suite"]) == suite(a["suite"])
    }
    if len(keys) == 1:
        name, pac, addr, role = keys.pop()
        if name and pac and addr and role == "EMERGENCY MEDICINE":
            return name
    return None


def sites():
    require(
        all(digest(BASE / f) == h for f, h in INPUTS.items())
        and digest(CMS) == PINS[CMS],
        "Input drift",
    )
    data = json.loads((BASE / "street.json").read_bytes())
    with CMS.open(encoding="utf-8-sig") as f:
        active = {
            r["Facility ID"]
            for r in csv.DictReader(f)
            if r["Emergency Services"] == "Yes"
        }
    hospitals = [
        h
        for h in data["hospitals"]
        if h["ccn"] in active
        and h["year"] == 2027
        and h["tier"] == "PREFERRED"
        and h["as_of"] == "2026-12-11"
        and h["kind"] == "FACILITY"
        and "HOSPITAL" in h["roles"]
    ]
    n = Counter(h["ccn"] for h in hospitals)
    clean = [
        h
        for h in hospitals
        if n[h["ccn"]] == 1 and not h["suite"] and h["roles"] == ["HOSPITAL"]
    ]
    for subset in (hospitals, clean):
        print(
            len(subset),
            len({h["ccn"] for h in subset}),
            len({(p, h["county"]) for h in subset for p in h["plans"]}),
        )
    taxes = defaultdict(set)
    for person, state, z, city, t in json.loads(
        (BASE / "centene_tax.json").read_bytes()
    )["rows"]:
        taxes[person, state, z, city].add(t)
    practices = json.loads((BASE / "centene_dac.json").read_bytes())["rows"]
    for a in data["clinicians"]:
        if not (
            a["registry_city_postal"]
            and a["year"] == 2027
            and a["tier"] == "PREFERRED"
            and a["accepting"] == "accepting"
            and a["as_of"] == "2026-12-11"
            and a["registry_county"] in (None, a["county"])
        ):
            continue
        tax = taxes[a["npi"], a["state"], a["postal"], a["city"]]
        if len(tax) != 1 or "207P00000X" not in next(iter(tax)).split():
            continue
        name = billing(a, practices)
        if not name:
            continue
        for h in hospitals:
            if (
                h["ccn"] == a["ccn"]
                and h["county"] == a["county"]
                and same(a, h)
                and set(h["plans"]) == set(a["plans"])
            ):
                yield a, name, h in clean and not a["suite"]


def verify(rows, label, business):
    overlaps = [
        r
        for r in rows
        if r["billing_class"] == "professional"
        and not r["modifiers"]
        and (not r["service_codes"] or "23" in r["service_codes"].split(","))
    ]
    if (
        len(
            {
                (
                    r["provider_group_id"],
                    r["billing_key"],
                    r["rate_group_id"],
                    r["tin_type"],
                    norm(r["business_name"]),
                )
                for r in overlaps
            }
        )
        != 1
    ):
        return False
    if not all(
        r["valid"] and r["tin_type"] == "ein" and norm(r["business_name"]) == business
        for r in overlaps
    ):
        return False
    return any(
        r["hit"]
        and label in r["labels"]
        and r["multiplicity"] == 1
        and r["service_codes"] == "23"
        and r["billing_code_type"] == "CPT"
        and r["modifiers"] == ""
        and r["setting"] == "outpatient"
        and r["negotiated_type"] == "negotiated"
        and r["negotiation_arrangement"] == "ffs"
        and r["expiration_date"] == "12/31/9999"
        and r["negotiated_rate"] > 0
        and Decimal(str(r["negotiated_rate"])) * 100 % 1 == 0
        for r in overlaps
    )


def inspect(db, a, name):
    st = a["state"]
    h = json.loads((BASE / "centene_audit.json").read_bytes())["states"][st]
    loc = Path(h["source"])
    require(digest(loc / "evidence.json") == h["typed"], "Typed manifest drift")
    m = json.loads((loc / "evidence.json").read_bytes())
    for f in ("groups.json", "rates.parquet", "rate_providers.parquet"):
        require(digest(loc / f) == m["hashes"][f], "Terms drift")
    groups = json.loads((loc / "groups.json").read_bytes())
    path = ACUTE / (st + ".parquet")
    require(
        digest(ACUTE / "index.json")
        == "8972679024a26e1ed2c15bd22a2afe8df7c229784327918c17c63a3a0166ef52",
        "Acute index drift",
    )
    index = json.loads((ACUTE / "index.json").read_bytes())[st]
    require(
        m["inputs"]["digest"] == h["sha256"]
        and index["declared_source_hashes"] == m["hashes"]
        and set(a["plans"]) == set(h["plans"]),
        "Plan scope changed",
    )
    require(
        digest(path) == index["sha256"] and index["panel"] == str(loc),
        "Provider projection drift",
    )
    q = db.execute(
        """with p as (select *,npi=? hit from read_parquet(?)),
        peers as (select * from p where billing_key in (select billing_key from p where hit)),
        rates as (select *, count(*) over(partition by rate_group_id) multiplicity from read_parquet(?))
        select * from peers join read_parquet(?) rp using(provider_group_id) join rates using(rate_group_id)
        where billing_code in (from unnest(?))""",
        [
            a["npi"],
            str(path),
            str(loc / "rates.parquet"),
            str(loc / "rate_providers.parquet"),
            CODES,
        ],
    )
    keys = [v[0] for v in q.description]
    grouped = defaultdict(list)
    for values in q.fetchall():
        r = dict(zip(keys, values))
        r["labels"] = groups[str(r["provider_group_id"])]
        grouped[r["billing_code"]].append(r)
    return {
        code: [
            (r["provider_group_id"], r["rate_group_id"])
            for r in rows
            if r["hit"] and not r["modifiers"] and r["service_codes"] == "23"
        ]
        for code, rows in grouped.items()
        if verify(rows, h["label"], name)
    }


if __name__ == "__main__":
    with duckdb.connect(config=CONFIG) as db:
        for site, business, valid in sites():
            matches = inspect(db, site, business)
            print(site["state"], len(site["plans"]), valid, matches if valid else {})

"""Offline Kansas admission screen with selected Medicare enrollment and maternity checks."""

import csv
import json
import sqlite3
from pathlib import Path

import duckdb

from scripts.discovery_enrollments import query
from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import ADMIT, REG, REPORT, ROOT, legal
from scripts.discovery_uhcmo_identity import street

SHA = "9702093af1ce5355d54ee28864dfc2d0ce8f594b5108d38455c84b206ac03920"
LOCAL = Path("build/discovery-uhcks")
SRC = ADMIT / SHA
HOSP = REPORT / "admission-links-3i9iwul7/hospitals" / (SHA + ".parquet")
FD = REPORT / "facility-directory-jqhgoes4/KS.parquet"
MAT = ROOT / "raw/national-coverage/maternity-oqnhahou/cms.csv"
PINS = {
    MAT: "bdb6a60ede8f1d25c08bad267dbf4076468fcc112a0480cb56f8a56018143918",
    SRC
    / "audit.json": "c87d9600e15f7a9717a3dafba7a550ec62b535a666f61d05e2a4c62d88884ef9",
    HOSP: "fec1a30e1c6b9381d4f323efdffcacb51ec48ccd80798369b4ef1366fbfec746",
    FD: "c6c528aed764147141b768f8a4ccbb6fed3ad4ded6a3602353d46fea7d4577bd",
}
PAIRS = {
    "1548750417": (
        "170191",
        "d23c90d16452e6467bdf8afa8fe4cccae91841a798504f5b9379ded7a42e6d6e",
    ),
    "1932151487": (
        "171382",
        "3a7965f52cf69d6f7f5839cce0a482b647dd076e00a0826b3453f5980a39a1ff",
    ),
    "1902805716": (
        "171319",
        "280437db176017ea5ae7d1c70a9066fc0db2da33b86f1c9dca335dd032ed2d22",
    ),
}
NO_DELIVERY = (
    "Not Applicable (our hospital does not provide inpatient labor/delivery care)"
)


def eligible(org, labels, bills, members):
    return (
        len(labels) == 1
        and members == 1
        and bills == 1
        and bool(org)
        and legal(org) == legal(labels[0])
    )


def read_evidence():
    with MAT.open() as f:
        rows = {
            (r["Facility ID"], r["Measure ID"]): r
            for r in csv.DictReader(f)
            if r["State"] in {"MO", "KS"}
            and r["Start Date"] == "01/01/2025"
            and r["End Date"] == "12/31/2025"
        }
    for c in ("261321", "261338", "261309", "170185", "170186", "170197", "170198"):
        require(rows[c, "SM_7"]["Score"] == NO_DELIVERY, "New service evidence")
    counties = {
        v[0].removesuffix(" County").upper(): k
        for k, v in json.loads(Path("site/us/data/KS.json").read_bytes()).items()
    }
    out = {}
    for n, (c, h) in PAIRS.items():
        require(
            all(digest(LOCAL / (k + ".json")) == h for k in [n, c]), "Enrollment drift"
        )
        [r] = json.loads((LOCAL / (n + ".json")).read_bytes())
        m = rows[c, "SM_7"]
        require(
            r["NPI"] == n
            and r["CCN"] == c
            and r["STATE"] == "KS"
            and r["CITY"] == m["City/Town"]
            and r["ZIP CODE"][:5] == m["ZIP Code"]
            and street(r["ADDRESS LINE 1"]) == street(m["Address"])
            and r["MULTIPLE NPI FLAG"] == "N",
            "Medicare site mismatch",
        )
        out[n] = {
            "ccn": c,
            "county": counties[m["County/Parish"]],
            "sha256": h,
            "queries": [query(k)[2] for k in [n, c]],
            "enrollment": r["ENROLLMENT ID"],
            "address": r["ADDRESS LINE 1"],
            "cms_address": m["Address"],
            "city": r["CITY"],
            "postal": m["ZIP Code"],
            "legal": r["ORGANIZATION NAME"],
            "dba": r["DOING BUSINESS AS NAME"],
            "role": r["PRACTICE LOCATION TYPE"],
            "SM_7": m["Score"],
            "PC_02_sample": rows[c, "PC_02"]["Sample"],
        }
    return out


def run():
    require(all(digest(p) == h for p, h in PINS.items()), "Review inputs")
    audit = json.loads((SRC / "audit.json").read_bytes())
    require(
        audit["digest"] == SHA
        and all(digest(SRC / k) == h for k, h in audit["hashes"].items()),
        "Admission drift",
    )
    proof = read_evidence()
    d = duckdb.connect(
        config={"threads": 1, "memory_limit": "70MB", "max_temp_directory_size": "0B"}
    )
    size = d.execute(
        """select sum(total_compressed_size) from parquet_metadata(?) where row_group_id in
    (select row_group_id from parquet_metadata(?) where path_in_schema='state' and stats_min_value<='KS' and stats_max_value>='KS')""",
        [str(REG)] * 2,
    ).fetchall()[0][0]
    require(0 < size < 3000000, "Recheck bounded registry read")
    for f in SRC.glob("*.parquet"):
        d.read_parquet(str(f)).create_view(f.stem)
    d.read_parquet(str(HOSP)).create_view("prior")
    d.read_parquet(str(FD)).create_view("directory")
    d.execute("""create view l as with p as (
    select *,count(distinct npi) over(partition by provider_group_id) members,
    count(distinct tin) over(partition by npi) bills,
    list(distinct business_name order by business_name) over(partition by npi) labels from providers)
    select * from p join rate_providers using(provider_group_id) join rates using(rate_group_id)
    where billing_code_type='MS-DRG' and billing_class='institutional' and setting='inpatient'
    and negotiated_type='negotiated' and negotiation_arrangement='ffs' and modifiers='' and service_codes=''
    and expiration_date='9999-12-31' and right(billing_code,3) in ('788','807')""")
    require(
        d.execute("select count(distinct npi) from l").fetchall()[0][0] == 29,
        "New scope",
    )
    d.execute(
        f"create temp table reg as select * from '{REG}' where state='KS' and kind='2' and npi in (select npi from l)"
    )
    old = dict(d.execute("select distinct unnest(npis),county from prior").fetchall())
    matched = dict(
        d.execute(
            "select npi,count(distinct plan_id) from directory group by npi"
        ).fetchall()
    )
    profiles = {}
    for n, org, city, postal, county, tax, members, bills, labels, groups in d.execute(
        """select npi,organization,city,postal,county,tax,max(members),bills,labels,list(distinct provider_group_id order by provider_group_id) from reg join l using(npi) group by all"""
    ).fetchall():
        profiles[n] = {
            "organization": org,
            "city": city,
            "postal": postal,
            "registry_county": county,
            "tax": tax,
            "linked_groups": groups,
            "max_members": members,
            "tin_count": bills,
            "all_labels": labels,
            "clean_singleton": eligible(org, labels, bills, members),
            "prior_county": old.get(n),
            "prior_matched_plans": matched.get(n, 0),
        }
    d.close()
    for n, r in proof.items():
        p = profiles[n]
        require(
            legal(p["organization"]) == legal(r["legal"])
            and p["registry_county"] is None
            and p["postal"] == r["postal"]
            and p["city"] == r["city"],
            "Registry enrollment mismatch",
        )
    require(
        len(profiles) == 14
        and sum(not p["registry_county"] for p in profiles.values()) == 7
        and not any(p["clean_singleton"] for p in profiles.values()),
        "Review opportunities",
    )
    db = sqlite3.connect(f"file:{REPORT}/inventory.sqlite?mode=ro", uri=True, timeout=2)
    try:
        basket = db.execute(
            "select plan,county,current_services from current_basket where issuer='94968'"
        ).fetchall()
        held = db.execute(
            "select count(distinct county),count(distinct plan),reason from admission_hold where sha=? group by reason",
            [SHA],
        ).fetchall()
    finally:
        db.close()
    return {
        "checked": "2026-12-25",
        "pins": {str(p): h for p, h in PINS.items()},
        "source": audit,
        "plans": sorted({p for p, c, s in basket}),
        "current_empty": sum(s == 0 for p, c, s in basket),
        "held": held,
        "registry_row_group_bytes": size,
        "profiles": profiles,
        "enrollments": proof,
        "capability_year": 2025,
        "explicit_no_delivery_ccns": [
            "261321",
            "261338",
            "261309",
            "170185",
            "170186",
            "170197",
            "170198",
        ],
        "prices_added": 0,
        "limits": "Prior directory matches alone do not establish absence. Historical hospital service measures cannot establish current availability or a contracted price.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

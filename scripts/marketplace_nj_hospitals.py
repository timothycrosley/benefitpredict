"""Private UHC NJ institutional observations. Never a direct price or eligibility claim."""

import csv
import gzip
import json
import re
from io import TextIOWrapper
from itertools import takewhile
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.marketplace_hospital_counties import CMS, INPUTS
from scripts.marketplace_workers import admissions
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PIN = "f728fb284ca12b7afdd04b1be7c9dc3172b72f501cf3c976f7febc65d2383da8"
SHA = "e097db576535a74bdb675739c7faa8d8308e7a848cce5dc4b4fc08c1749063c8"
PRODUCT = "37777NJ010"
INDEX = ROOT / "cache/discovery19/d881a2ea7a8859f8"
DIRECTORY = ROOT / "raw/national-discovery/JSON_Providers_NJIEX.json"
HISTORY = ROOT / "raw/parity20/newjerseysbepuf2026.zip"
RAW = ROOT / "raw/marketplace-dec19/blobs/e0" / (SHA + ".gz")
NETWORK = "New Jersey Provider Network"
GROUPS = {
    951: ("1467440743", "310031"),
    1086: ("1598144362", "310050"),
    1429: ("1053316844", "310061"),
}
TIER = "NON-PREFERRED"


def legal(name):
    return re.sub(
        "[^A-Z0-9]",
        "",
        re.sub(r"[, ]+(INC|LLC)\.?$", "", name.upper().replace("&", " AND ")),
    )


def product_route(index, url):
    require(
        index["last_updated_on"] == "2027-01-01"
        and index["reporting_entity_name"] == "United-Healthcare-Insurance-Company",
        "NJ index stamp",
    )
    (s,) = [
        s
        for s in index["reporting_structure"]
        if any(
            p["plan_id"] == PRODUCT and p["plan_name"] == "New-Jersey-Provider-Network"
            for p in s["reporting_plans"]
        )
    ]
    (p,) = s["reporting_plans"]
    require(
        p["plan_id_type"] == "HIOS"
        and p["plan_market_type"] == "individual"
        and p["issuer_name"] == index["reporting_entity_name"]
        and [f["location"] for f in s["in_network_files"]] == [url]
        and url.endswith("_NJNETWORKEXGN_in-network-rates.json.gz"),
        "NJ product route",
    )


def plans(db, folder, m):
    with ZipFile(HISTORY) as z:

        def read(table):
            with TextIOWrapper(
                z.open("NJ" + table + "05072026.csv"), encoding="cp1252"
            ) as f:
                for r in csv.DictReader(f):
                    if (
                        r["ISSUER ID"] == "37777"
                        and r["BUSINESS YEAR"] == "2026"
                        and r["MARKET COVERAGE"] == "Individual"
                    ):
                        yield r

        (area,) = [
            r
            for r in read("ServiceAreas")
            if r["DENTAL PLAN ONLY"] == "No" and r["SERVICE AREA ID"] == "NJS011"
        ]
        require(
            area["COVER ENTIRE STATE"] == "true"
            and not area["ZIP CODE"]
            and not area["COUNTY"],
            "Prior statewide geography",
        )
        old = {
            r["STANDARD COMPONENT ID"]
            for r in read("Plans")
            if r["DENTAL ONLY PLAN"] == "No"
            and r["NETWORK ID"] == "NJN011"
            and r["SERVICE AREA ID"] == "NJS011"
            and r["HIOS PRODUCT ID"] == PRODUCT
            and r["PLAN ID"] == r["STANDARD COMPONENT ID"] + "-01"
        }
    ids = json.loads((folder / "ids.json").read_bytes())["plans"]
    now = [
        p
        for p in json.loads((folder / "JSON_PLANS_NJ.json").read_bytes())
        if 2027 in p["years"] and p["plan_id"].startswith(PRODUCT)
    ]
    require(
        len(now) == 6 and old == set(m["plans"]) == {p["plan_id"] for p in now},
        "NJ continuing plans",
    )
    pairs = set()
    for p in now:
        pid = p["plan_id"]
        x = ids[pid]
        require(
            p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["network"] == [{"network_tier": TIER}]
            and p["marketing_name"] == x["rbis_name"]
            and p["summary_url"].endswith(pid + "-01.en.2027.pdf")
            and x["rbis_area"] == "NJS011"
            and x["rbis_network"] == "NJN011"
            and x["product"] == PRODUCT
            and x["exchange"] == x["rbis_published"] == "Yes"
            and not x["missing_from_published_rbis"]
            and not x["rbis_extra_excluded"]
            and x["local_id"] == m["plans"][pid]["local_id"]
            and set(x["county"]) == {f"34{i:03}" for i in range(1, 42, 2)},
            "NJ 2027 identity",
        )
        pairs.update((c, x["local_id"], pid) for c in x["county"])
    current = set(
        db.execute(
            """select county,local_id,hios_id from nj_identity where issuer='37777' and status='verified' and filing='URR-37777NJ-2027-10' and substr(hios_id,1,10)='37777NJ010'"""
        )
    )
    require(current == pairs, "NJ verified aliases")
    return old


def raw_groups():
    groups = {}
    with gzip.open(RAW, "rb") as stream:
        # Check every billing group, then stop before the large pricing array.
        header = takewhile(
            lambda e: e[:2] != ("provider_references", "end_array"), ijson.parse(stream)
        )
        for obj in ijson.items(header, "provider_references.item"):
            k = obj["provider_group_id"]
            if k not in GROUPS:
                continue
            (g,) = obj["provider_groups"]
            tin = g["tin"]
            require(
                k not in groups
                and obj["network_name"] == [NETWORK]
                and g["npi"] == [GROUPS[k][0]]
                and tin["type"] == "ein"
                and re.fullmatch(r"\d{9}", tin["value"]),
                "NJ billing group",
            )
            groups[k] = (tin["value"], tin["business_name"])
    require(groups.keys() == GROUPS.keys(), "NJ missing group")
    return groups


def address(a, street, city, postal):
    return (
        a["state"] == "NJ"
        and a["zip"] == postal
        and a["city"].upper() == city
        and a["address"].upper() == street
    )


def directory(sites, pids):
    hits = {}
    with DIRECTORY.open("rb") as f:
        for item in ijson.items(f, "item"):
            n = item["npi"]
            if n not in sites or item["type"] != "FACILITY":
                continue
            _, _, street, city, postal, _ = sites[n]
            if not any(address(a, street, city, postal) for a in item["addresses"]):
                continue
            require(
                item["last_updated_on"] == "2026-12-23"
                and item["facility_type"]
                in (["ACUTE CARE HOSPITAL"], ["GENERAL HOSPITAL W MH/SA"]),
                "NJ site date or type",
            )
            for p in item["plans"]:
                pid = p["plan_id"]
                if pid in pids and 2027 in p["years"]:
                    require(
                        p["plan_id_type"] == "HIOS-PLAN-ID"
                        and p["network_tier"] == TIER
                        and (n, pid) not in hits,
                        "NJ directory tier",
                    )
                    hits[n, pid] = item["facility_name"]
    require(len(hits) == 18, "NJ site coverage")
    return hits


def screened(d, groups):
    q = d.execute
    with CMS.open(encoding="utf-8-sig") as f:
        cms = {
            r["Facility ID"]: (
                r["Address"].upper().removesuffix(" ROAD") + " RD",
                r["City/Town"].upper(),
                r["ZIP Code"],
            )
            for r in csv.DictReader(f)
            if r["State"] == "NJ" and r["Address"].upper().endswith(" ROAD")
        }
    sites = {}
    for k, (npi, ccn) in GROUPS.items():
        (site,) = q(
            """select m.county,ccn,street,city,postal,organization from matches m join registry r using(npi,state,city,postal,county)
           where npi=? and state='NJ' and kind='2' and contains(tax,'282N00000X')""",
            [npi],
        ).fetchall()
        require(
            site[1] == ccn
            and site[2:5] == cms[ccn]
            and legal(site[5]) == legal(groups[k][1]) != "",
            "NJ legal site",
        )
        sites[npi] = site
    units = {}
    for k, tin, business, npi, county, code, cents, basket in q(
        """select p.provider_group_id,p.tin,p.business_name,p.npi,h.county,h.code,h.cents,b.code is not null
      from rates r join rate_providers using(rate_group_id) join providers p using(provider_group_id)
      join hospital h on h.tin=p.tin and h.npis=[p.npi] and h.code='MS-DRG-'||right(r.billing_code,3)
      left join basket b on b.code=h.code
      where p.provider_group_id in (951,1086,1429) and h.state='NJ' and h.sha=? and h.network=?
      and h.snapshot='2026-12-01' and h.participation='unverified' and h.cents=round(r.negotiated_rate*100)
      and abs(r.negotiated_rate*100-h.cents)<0.000001 and r.negotiated_rate between 1 and 250000
      and r.billing_code_type='MS-DRG' and regexp_full_match(r.billing_code,'0[0-9]{3}')
      and r.billing_class='institutional' and r.negotiated_type='negotiated' and r.setting='inpatient'
      and r.negotiation_arrangement='ffs' and r.modifiers='' and r.service_codes=''
      and r.expiration_date=h.expires and h.expires='9999-12-31'""",
        [SHA, NETWORK],
    ).fetchall():
        require(
            npi == GROUPS[k][0]
            and groups[k] == (tin, business)
            and county == sites[npi][0]
            and (k, code) not in units,
            "NJ rate ambiguity",
        )
        units[k, code] = (cents, basket)
    require(len(units) == 92, "NJ DRG screens")
    return sites, units


def audit(db, folder):
    manifest = folder / "manifest.json"
    require(hashfile(manifest) == PIN, "NJ admission review")
    m = json.loads(manifest.read_bytes())
    for name, sha in m["inputs"].items():
        p = Path(name)
        require(
            hashfile(p if p.is_absolute() else folder / p.name) == sha,
            "NJ input drift " + name,
        )
    path = folder / "opportunities.csv"
    require(
        hashfile(path) == m["files"][path.name] and hashfile(CMS) == INPUTS[CMS],
        "NJ site inputs",
    )
    source = m["source"]
    product_route(json.loads(INDEX.read_bytes()), source["source"])
    pids = plans(db, folder, m)
    record = next(r for r in admissions() if r["digest"] == SHA)
    require(all(record[k] == v for k, v in source.items()), "NJ rate source")
    base = record["folder"]
    for name, sha in source["hashes"].items():
        require(hashfile(base / name) == sha, "NJ typed rate drift")
    require(
        json.loads((base / "meta.json").read_bytes())["last_updated_on"]
        == "2026-12-01",
        "NJ rate date",
    )
    groups = raw_groups()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "380MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for name in (
            "providers",
            "rates",
            "rate_providers",
            "matches",
            "registry",
            "basket",
            "hospital",
        ):
            file = base / (name + ".parquet")
            if name in ("matches", "registry", "basket", "hospital"):
                leaf = SHA + ".parquet" if name == "hospital" else file.name
                (file,) = [Path(p) for p in m["inputs"] if Path(p).name == leaf]
            d.read_parquet(str(file)).create_view(name)
        sites, units = screened(d, groups)
    hits = directory(sites, pids)
    accepted = []
    held = []
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            pid, n, k, code, c = (
                r["plan_id"],
                r["npi"],
                int(r["group_id"]),
                r["code"],
                r["county"],
            )
            if k not in GROUPS:
                held.append((pid, c, n, code, "legal name mismatch"))
                continue
            cents, basket = units[k, code]
            require(
                n == GROUPS[k][0]
                and (
                    c,
                    r["ccn"],
                    r["street"],
                    r["city"],
                    r["postal"],
                    r["organization"],
                )
                == sites[n]
                and r["facility"] == hits[n, pid]
                and r["business_name"] == groups[k][1]
                and r["observed"] == "2026-12-23"
                and r["tier"] == TIER
                and r["local_id"] == m["plans"][pid]["local_id"]
                and r["product"] == PRODUCT
                and r["scope"] == "product inference only"
                and r["expiration_date"] == "9999-12-31"
                and int(r["cents"]) == cents
                and r["basket_unit"] == str(basket),
                "NJ site evidence mismatch",
            )
            detail = dict(
                r,
                manifest_sha=PIN,
                snapshot="2026-12-01",
                directory_sha=m["inputs"][str(DIRECTORY)],
                index_stamp=m["index_stamp"],
                participation="unverified",
                billing_class="institutional",
                setting="inpatient",
                negotiation_arrangement="ffs",
            )
            accepted.append(
                (
                    c,
                    r["local_id"],
                    pid,
                    n,
                    code,
                    cents,
                    int(basket),
                    SHA,
                    json.dumps(detail, sort_keys=True),
                )
            )
    require(
        len(accepted) == len({(a[2], a[3], a[4]) for a in accepted}) == 552
        and len(held) == 204
        and sum(a[6] for a in accepted) == 24,
        "NJ route totals",
    )
    return (
        accepted,
        held,
        [
            (m["index"], m["inputs"][str(INDEX)]),
            (m["directory"], m["inputs"][str(DIRECTORY)]),
            (
                m["plan_directory"],
                m["inputs"]["build/discovery-uhchosp/JSON_PLANS_NJ.json"],
            ),
            (source["source"], SHA),
        ],
    )


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='nj_hospitals'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    accepted, held, sources = audit(db, Path(folder))
    with db:
        db.execute(
            "create table if not exists nj_hospital_evidence(county,local_id,hios_id,npi,code,cents,basket,sha,detail,primary key(county,hios_id,npi,code)) without rowid"
        )
        db.execute(
            "create table if not exists nj_hospital_held(hios_id,county,npi,code,reason,primary key(county,hios_id,npi,code)) without rowid"
        )
        db.execute("delete from nj_hospital_evidence")
        db.execute("delete from nj_hospital_held")
        db.executemany(
            "insert into nj_hospital_evidence values(?,?,?,?,?,?,?,?,?)", accepted
        )
        db.executemany("insert into nj_hospital_held values(?,?,?,?,?)", held)
        db.executemany("insert or ignore into source values(?,?)", sources)
        db.execute("replace into imported values('nj_hospitals',?)", (str(folder),))

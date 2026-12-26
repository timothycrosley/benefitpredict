"""Validate New Jersey medical-file evidence for product-level screening only.

Use network groups from the disclosure, exact plan IDs from the directory and
the issuer's county list. Emit aggregate counts only. Never infer cost-sharing tiers.
"""

import argparse
import gzip
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import duckdb
import ijson

from .broad_roster import ROLES, wa
from .discovery_mmo_facility import MATCH_SHA, REG_SHA, street
from .discovery_nj import ADV, HOSP
from .discovery_rates import digest, require

MRF = "https://storage.googleapis.com/ihg-dart-edw-mrf-prod-public/ahnj/2026-10-31_AHINSMRF1.json.gz"
DIR = "https://storage.googleapis.com/ihg-dart-edw-mrf-prod-public/pennie/91762-md-provider.json"
INDEX = "https://storage.googleapis.com/ihg-dart-edw-mrf-prod-public/ahnj/2026-11-01_ahnj_index.json"
INDEX_SHA = "f10c61f5b1af15ad9f8ec1b338c9d7cb2da144fb6021e4e629c303e492e227a3"
MRF_SHA = "b0e6358ef497669a56b342a91aff00983a81427d2c4bc4eef4e68e012fa2a323"
DIR_SHA = "e19f3d6a3fd691503e0a2fe9301faa7eb331b72bc14f6048357844a691fc8868"
IDS_SHA = "36de7485cc78790bbc1261c498695054b2793ef66a1f624311cc1baa2aeda6b2"
INPUTS = {
    "rates": "8ec8a822f75b71bc3e27e4941e0d68b9b6278d2ba8be9d8d2fd9ded2cdce9b42",
    "rate_providers": "9101e84130bae7e8de209f23154c1fd52a1f8fc3b5030b017e77d5638c7167c0",
    "providers": "3470eee3a80b6e57c93b38021eda630205151dd96accb59802fe67e317496e47",
}
GROUPS = "01eac5c7ad60d37bb51c67d4ceaf76bc254f972deb4105d2b79c72eb437c8fce"


def index_route(index):
    rows = []
    for r in index["reporting_structure"]:
        if any(
            p["plan_id_type"] == "hios"
            and p["plan_market_type"] == "individual"
            and p["plan_id"] == "91762NJ007"
            for p in r["reporting_plans"]
        ):
            rows.append(
                [
                    e["location"]
                    for e in r["in_network_files"]
                    if "/ahnj/" in e["location"]
                ]
            )
    require(rows == [[MRF]], "Review changed or nonunique index route")


def match_reference(db, file, norm):
    require(
        digest(file) == MRF_SHA and digest(norm / "groups.json") == GROUPS,
        "Version change",
    )
    labels = json.loads((norm / "groups.json").read_text())
    groups = {}
    triples = set()
    with gzip.open(file) as g:
        for r in ijson.items(g, "provider_references.item"):
            rid = r["provider_group_id"]
            names = r["network_name"]
            if str(rid) not in labels:
                require(
                    all(g["npi"] == [0] for g in r["provider_groups"]),
                    "Missing nonzero group",
                )
                continue
            require(labels[str(rid)] == names, "Raw label mismatch")
            if names not in ([ADV], [HOSP]):
                continue
            require(rid not in groups, "Duplicated provider group")
            groups[rid] = names[0]
            for p in r["provider_groups"]:
                billing = p["tin"]
                require(
                    billing["type"] == "ein"
                    and re.fullmatch(r"[0-9]{2}-[0-9]{7}", billing["value"]),
                    "Review billing field",
                )
                for n in p["npi"]:
                    if re.fullmatch(r"1[0-9]{9}", str(n)):
                        triples.add((rid, billing["value"], str(n)))
    db.execute("create temp table labels(provider_group_id bigint,panel varchar)")
    db.executemany("insert into labels values (?,?)", list(groups.items()))
    actual = db.execute("""select distinct provider_group_id,tin,npi from providers join labels using(provider_group_id)
                   where tin_type='ein' and regexp_full_match(npi,'1[0-9]{9}')""").fetchall()
    require(triples == set(actual) and triples, "Raw billing reference mismatch")
    return dict(Counter(groups.values())), len(triples)


def plan_keys(r, ids):
    return {
        p["plan_id"]
        for p in r["plans"]
        if p["plan_id"] in ids
        and p["plan_id_type"] == "HIOS-PLAN-ID"
        and 2027 in p["years"]
        and p["network_tier"] == "IN-NETWORK"
    }


def location(db, directory, plans, registry, hospitals):
    q = db.execute
    q("""create temp table enrolled(plan varchar,panel varchar,county varchar)""")
    db.executemany(
        "insert into enrolled values (?,?,?)",
        [
            (pid, p["tiered_product"], c)
            for pid, p in plans.items()
            for c in p["county"]
            if p["tiered_product"]
        ],
    )
    q("""create temp table roster as select distinct provider_group_id,panel,tin,upper(trim(business_name)) as business,npi
        from providers join labels using(provider_group_id) where tin_type='ein' and length(trim(business_name))>2
        and regexp_full_match(npi,'1[0-9]{9}')""")
    clinicians = {
        n: (county, city, postal)
        for n, county, city, postal in q(
            """select npi,county,upper(trim(city)),postal from read_parquet(?)
       semi join roster using(npi) where kind='1' and state='NJ' and county is not null""",
            [str(registry)],
        ).fetchall()
    }
    hospitals_by_npi = {
        n: (county, city, postal, street(s), ccn)
        for n, county, city, postal, s, ccn in q(
            """select h.npi,h.county,upper(trim(h.city)),h.postal,h.street,h.ccn
       from read_parquet(?) h join read_parquet(?) p using(npi) semi join roster using(npi)
       where p.kind='2' and p.state='NJ' and h.state='NJ' and p.postal=h.postal and (p.county is null or p.county=h.county)
       qualify count(*) over(partition by h.npi)=1""",
            [str(hospitals), str(registry)],
        ).fetchall()
    }
    hits = set()
    seen = Counter()
    types = Counter()
    with directory.open("rb") as stream:
        for r in ijson.items(stream, "item"):
            n = str(r["npi"])
            if n not in clinicians and n not in hospitals_by_npi:
                continue
            if r["last_updated_on"] != "2026-12-10":
                continue
            pids = plan_keys(r, plans)
            types[r["type"]] += 1
            seen.update(pids)
            is_office = n in clinicians and r["type"] == "INDIVIDUAL"
            is_facility = n in hospitals_by_npi and r["type"] in ("FACILITY", "GROUP")
            if not (is_office or is_facility):
                continue
            info = clinicians[n] if is_office else hospitals_by_npi[n]
            county, city, postal = info[:3]
            if not any(
                a["state"] == "NJ"
                and str(a["zip"])[:5] == postal
                and a["city"].strip().upper() == city
                and a.get("address", "").strip()
                and (is_office or street(a["address"]) == info[3])
                for a in r["addresses"]
            ):
                continue
            for pid in pids:
                if county in plans[pid]["county"] and plans[pid]["tiered_product"]:
                    hits.add((n, pid, county, "" if is_office else info[4]))
    q("create temp table matches(npi varchar, plan varchar,county varchar,ccn varchar)")
    if hits:
        q(
            """insert into matches select unnest(?),unnest(?),unnest(?),unnest(?)""",
            list(zip(*hits, strict=True)),
        )
    q(
        """create temp table supported as
        select distinct m.*,e.panel,r.provider_group_id,r.tin,r.business,reg.tax
        from matches m join enrolled e using(plan,county) join roster r using(npi,panel)
        join read_parquet(?) reg using(npi)
        where (e.panel=? or m.ccn<>'')""",
        [str(registry), ADV],
    )
    return {
        "observed": dict(seen),
        "types": dict(types),
        "site_matches": len(hits),
        "roster": q(
            "select panel,count(distinct npi),count(distinct tin),count(distinct plan) from supported group by panel order by 1"
        ).fetchall(),
    }


def summarize(db):
    q = db.execute
    q("""create temp table eligible as
         with singletons as (select rate_group_id from rates group by 1 having count(*)=1)
         select rate_group_id,billing_code code,billing_class,round(negotiated_rate*100)::bigint cents
         from rates semi join singletons using(rate_group_id)
         where billing_code_type='CPT' and negotiation_arrangement='ffs' and negotiated_type='negotiated'
           and modifiers='' and expiration_date='9999-12-31' and isfinite(negotiated_rate) and negotiated_rate>=0.20
           and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7
           and ((billing_class='professional' and setting='both' and service_codes='11')
            or (billing_class='institutional' and setting='outpatient' and service_codes=''))""")
    codes = [
        r[0]
        for r in q(
            "select distinct code from eligible where billing_class='professional' order by 1"
        ).fetchall()
    ]
    definitions = [
        (code, role, prefix)
        for code in codes
        for role, mode, places in wa.rules("CPT", code)
        if mode == "" and "11" in places and role in ROLES
        for prefix in ROLES[role]
    ]
    q("create temp table permitted(code varchar,role varchar,prefix varchar)")
    db.executemany("insert into permitted values(?,?,?)", definitions)
    q("""create temp table leads as
       with unit as (select distinct s.*,code,billing_class,cents from supported s join rate_providers using(provider_group_id)
          join eligible using(rate_group_id) where (s.ccn='')=(billing_class='professional')
          window w as (partition by plan,county,tin,code,billing_class)
          qualify min(cents) over w=max(cents) over w and min(business) over w=max(business) over w),
       staff as (select *,unnest(string_split(tax,' ')) as specialty from unit where ccn='')
       select distinct plan,county,panel,code,role,npi,tin from staff join permitted using(code) where starts_with(specialty,prefix)
       union all select distinct plan,county,panel,code,'outpatient_facility',npi,tin from unit where ccn<>''""")
    return [
        dict(
            zip(
                (
                    "plan",
                    "county",
                    "network_label",
                    "code",
                    "role",
                    "billing_ids",
                    "npis",
                ),
                row,
                strict=True,
            )
        )
        for row in q("""select plan,county,panel,code,role,count(distinct tin),count(distinct npi)
                      from leads group by all order by 1,2,3,4,5""").fetchall()
    ]


def run(root, norm, ids, hospitals, out):
    registry = root / "staging/national-providers-20261220/registry.parquet"
    directory = root / "raw/national-discovery/91762-md-provider.json"
    file = root / "raw/national-discovery/2026-10-31_AHINSMRF1.json.gz"
    index = root / "archive/blobs/f1" / (INDEX_SHA + ".json.zst")
    raw = subprocess.check_output(["zstdcat", index])
    require(
        hashlib.sha256(raw).hexdigest() == INDEX_SHA and norm.name == MRF_SHA,
        "Index or file mismatch",
    )
    index_route(json.loads(raw))
    require(
        digest(registry) == REG_SHA
        and digest(directory) == DIR_SHA
        and digest(hospitals) == MATCH_SHA
        and digest(ids) == IDS_SHA,
        "Input drift",
    )
    plans = {
        k: p
        for k, p in json.loads(ids.read_bytes())["plans"].items()
        if p["issuer"] == "91762"
    }
    db = duckdb.connect(
        config={"threads": 1, "memory_limit": "384MB", "max_temp_directory_size": "0GB"}
    )
    for key, h in INPUTS.items():
        path = norm / (key + ".parquet")
        require(digest(path) == h, "Normalized input drift")
        db.read_parquet(str(path)).create_view(key)
    counts, triples = match_reference(db, file, norm)
    print(counts, triples)
    loc = location(db, directory, plans, registry, hospitals)
    print(loc)
    links = summarize(db)
    print(
        len(links),
        len({(r["plan"], r["county"]) for r in links}),
        len({r["code"] for r in links}),
    )
    print(
        Counter(
            (r["network_label"], r["code"], r["role"])
            for r in links
            if r["code"] in ("99213", "99203")
        )
    )
    report = {
        "checked": "2026-12-25",
        "plans": plans,
        "index": INDEX,
        "index_sha256": INDEX_SHA,
        "source": MRF,
        "source_sha256": MRF_SHA,
        "directory": DIR,
        "directory_sha256": DIR_SHA,
        "registry_sha256": REG_SHA,
        "hospitals_sha256": MATCH_SHA,
        "crosswalk_sha256": IDS_SHA,
        "snapshot": "2026-10-31",
        "directory_date": "2026-12-10",
        "normalized": str(norm),
        "hashes": INPUTS,
        "groups_sha256": GROUPS,
        "raw_label_counts": counts,
        "verified_billing_triples": triples,
        "location": loc,
        "opportunities": links,
        "limits": "Product only. Individual 91762NJ007 shares a disclosure with employer plans. No cost-sharing tier inference. Hospital Advantage only for sites with CMS hospital proof. GROUP directory rows used only for registered type-2 hospitals with exact NPI, city, ZIP and normalized street. Exclude group PPO labels, Hunterdon, imprecise billing groups and empty clinician addresses. 0093 and 0007 separately flag earlier unpublished RBIS. Unmodified professional both POS 11 only or outpatient institutional unspecified POS, negotiated single term and specialty screen. No new validated prices.",
    }
    with out.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "norm", "ids", "hospitals", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

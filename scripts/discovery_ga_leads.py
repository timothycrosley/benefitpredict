"""Strict professional practice leads for the retained Georgia file. No releases."""

import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.discovery_ga import LEADS, PINS, PRODUCT, RATE_SHA, TIC_SHA
from scripts.discovery_ky import digest, require

SETTINGS = "4aa7ee4ba8a9a7a4d84d502c4edf4aef61e3fcb8d8b6e248787b81f09f1a4cf5"
REVIEW = "dc171fe205239d6850bbf93b6c0fbf7ef24ea716264fe05fa912891d16bec1e3"
HOLD = "70893GA0030076"
SBC = "3e839e957205d4006ae3d44551c0a258332b13bc85a08092b0cdb19a0c9618fd"
INPUTS = {
    "rates": "163410f191e32313af4acd23400bc98ce4c7629f0d5281d51be572ea6ae4b61b",
    "rate_providers": "357cd7a9d59cf4ec19aabdffd3dcc49ef2d14f5c9cfae7df707e00d8ea35858b",
    "providers": "65e84322c89127556db874cf3d472fecb96e6833a05ebe30ef7dd9e6b268611a",
    "practices": "4aedfc853d94663e29c03826e08300b9eac63cdab8b0ce58a7aac116eac02191",
    "catalog": "2d18f515eaf87a2c69fccb32ae27ac4beb413078f65c4ec03d60b93424384dc7",
    "addresses": "67a875bf5715d0d94a40e8d63122447aa1dd7188a8e698450cd3ec826a20b1e6",
}
CODES = (
    "99213",
    "99203",
    "99395",
    "93000",
    "90837",
    "90834",
    "90791",
    "90847",
    "12001",
    "11402",
    "11102",
    "69210",
    "17000",
    "99214",
    "20610",
)


def exact_title(pid, issuer, short, titles):
    """Match a whole published name exactly once within a specific HIOS product."""
    found = [
        (kind, "Ambetter GA " + name)
        for kind, name in (("directory", issuer), ("grid", short))
        if titles[pid[:10], "Ambetter GA " + name]
    ]
    require(len(found) == 1 and titles[pid[:10], found[0][1]] == 1, "Ambiguous title")
    return found[0]


def reconcile(root, shared, db, info):
    index = root / "cache/national-coverage" / (TIC_SHA + ".json")
    require(
        digest(index) == TIC_SHA
        and digest(shared / "grid.csv") == PINS["grid.csv"]
        and digest(shared / "plans.json") == PINS["plans.json"],
        "Source drift",
    )
    rows = json.loads(index.read_bytes())["reporting_structure"]
    titles = Counter(
        (r["plan_id"], r["plan_name"])
        for g in rows
        if [u["location"] for u in g.get("in_network_files", [])]
        == [info["tic"]["url"]]
        for r in g["reporting_plans"]
        if r["plan_id_type"] == "hios"
        and r["plan_market_type"] == "individual"
        and r["issuer_name"] == "Ambetter from Centene"
    )
    directory = {
        r["plan_id"]: r["marketing_name"]
        for r in json.loads((shared / "plans.json").read_bytes())
        if 2027 in r["years"]
    }
    with (shared / "grid.csv").open() as f:
        grid = {
            r["HiosID"][:14]: " ".join((r["PlanMktgName1"], r["PlanMktgName2"])).strip()
            for r in csv.DictReader(f)
            if r["State"] == "GA" and r["HiosID"].endswith("-01")
        }
    result = {}
    for (
        pid,
        title,
        network,
        fips,
    ) in db.execute("""select plan_id,name,network_name,list(distinct county order by county)
           from catalog where year=2027 and plan_id like '70893GA%' group by all""").fetchall():
        require(
            pid not in result
            and PRODUCT[pid[:10]] == network
            and pid in info["products"][network]["plans"],
            "Catalog mismatch",
        )
        basis, match = exact_title(pid, directory[pid], grid[pid], titles)
        record = {
            "counties": len(fips),
            "fips": fips,
            "network": network,
            "product": pid[:10],
            "source": basis,
            "tic_name": match,
        }
        if pid == HOLD:
            source = root / "raw/parity20/sbc-9f2fc3dc22479de5"
            require(digest(source) == SBC, "SBC changed")
            first = subprocess.check_output(
                ["pdftotext", "-layout", "-f", "1", "-l", "1", source, "-"], text=True
            )
            require(
                title + ":" in first
                and "01/01/2027" in first
                and "12/31/2027" in first
                and titles[pid[:10], "Ambetter GA " + title] == 1,
                "Conflicting SBC",
            )
            record.update(
                held=True,
                sbc_tic_name="Ambetter GA " + title,
                sbc_sha256=SBC,
                sbc=f"https://api.centene.com/SBC/2027/{pid}-01.pdf",
            )
        else:
            require(title == directory[pid], "Review catalog title")
        result[pid] = record
    require(
        len(result) == len(grid) == 36
        and sum(p["counties"] for p in result.values()) == 4065,
        "Catalog count",
    )
    return result


def terms(db):
    db.execute(
        """create temp table eligible as
        with singletons as (select rate_group_id from rates group by 1 having count(*)=1)
        select rate_group_id,billing_code as code,round(negotiated_rate*100)::bigint cents
        from rates semi join singletons using(rate_group_id)
        where billing_code in (from unnest(?)) and billing_code_type='CPT' and billing_class='professional'
          and setting='outpatient' and service_codes='11' and modifiers=''
          and negotiation_arrangement='ffs' and negotiated_type='negotiated'
          and isfinite(negotiated_rate) and negotiated_rate>=0.20
          and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7
          and try_strptime(expiration_date,'%m/%d/%Y')::date>=date '2027-01-01'""",
        [list(CODES)],
    )


def check(db, info):
    q = db.execute
    terms(db)
    q("create temp table panel_names(panel varchar,provider_group_id bigint)")
    db.executemany(
        "insert into panel_names values (?,?)",
        [
            (name, g)
            for name, (_, label) in LEADS.items()
            for g in info["tic"]["labels"][label]["groups_with_ga_directory_npis"]
        ],
    )
    q("create temp table panels(panel varchar,plan_set varchar)")
    db.executemany(
        "insert into panels values (?,?)",
        [
            (name, key)
            for key, names in info["directory"]["plan_sets"].items()
            for name in names
        ],
    )
    q("create temp table allowed(code varchar,role varchar,prefix varchar)")
    db.executemany(
        "insert into allowed values(?,?,?)",
        [
            (code, role, prefix)
            for code in CODES
            for role, mode, places in wa.rules("CPT", code)
            if mode == "" and "11" in places
            for prefix in ROLES[role]
        ],
    )
    q("""create temp table local as
        select distinct r.npi,r.county,r.postal,r.tax,upper(trim(r.city)) city,panel
        from registry r join (select distinct npi,postal,upper(trim(city)) city,panel from addresses join panels using(plan_set)
            where state='GA' and as_of=date '2026-12-11' and length(trim(street))>0) a
        on r.npi=a.npi and r.postal=a.postal and upper(trim(r.city))=a.city
        join (select distinct county,network_name from catalog where year=2027 and plan_id like '70893GA%') c
        on r.county=c.county and c.network_name=a.panel
        where r.state='GA' and r.kind='1' and regexp_full_match(r.npi,'1[0-9]{9}') and regexp_full_match(r.postal,'[0-9]{5}')""")
    q("""create temp table roster as select distinct provider_group_id,'t'||replace(tin,'-','') as org,npi
        from providers semi join local using(npi)
        semi join (select provider_group_id from rate_providers join eligible using(rate_group_id)) using(provider_group_id)
        where regexp_full_match(tin,'[0-9]{2}-[0-9]{7}') and length(trim(business_name))>2""")
    q(
        """create temp table targeted as select distinct org,county,upper(trim(city)) city,role,code,cents
        from practices where basis='negotiated' and modifier='' and code in (from unnest(?))
        and regexp_full_match(org,'t[0-9]{9}') and cents>=20
        qualify min(cents) over(partition by org,county,code,role)=max(cents) over(partition by org,county,code,role)""",
        [list(CODES)],
    )
    q("""create temp table checked as
        with prices as (select distinct provider_group_id,org,county,city,code,cents,panel,npi,tax
            from roster join local using(npi) join panel_names using(provider_group_id,panel)
            join rate_providers using(provider_group_id) join eligible using(rate_group_id)
            qualify min(cents) over(partition by org,county,code,panel)=max(cents) over(partition by org,county,code,panel)),
        supported as (select distinct prices.*,role from prices join targeted using(org,county,city,code,cents))
        select distinct provider_group_id,panel,county,org,npi,code,role,cents from
         (select *,unnest(string_split(tax,' ')) specialty from supported)
         join allowed using(code,role) where starts_with(specialty,prefix)""")
    return [
        {
            "network": panel,
            "code": code,
            "role": role,
            "counties": n,
            "at_least_three_billing_ids": multi,
            "billing_ids": orgs,
            "npis": npis,
        }
        for panel, code, role, n, multi, orgs, npis in q("""select panel,code,role,count(distinct county),count(distinct county) filter (where cnt>=3),count(distinct org),count(distinct npi)
            from (select *,count(distinct org) over(partition by panel,county,code,role) cnt from checked)
            group by all order by 1,2,3""").fetchall()
    ]


def typed(stream, wanted):
    """Require an exact raw group, EIN and NPI match for every qualified row."""
    remaining = set(wanted)
    by_group = defaultdict(set)
    for gid, _, npi in wanted:
        by_group[gid].add(npi)
    types = Counter()
    complete = False
    total = 0
    group = None
    candidates = set()
    for key, event, value in ijson.parse(stream):
        if key == "provider_references" and event == "end_array":
            complete = True
            break
        if key == "provider_references.item.provider_group_id":
            group = value
            candidates = by_group.get(group, set())
            total += 1
        elif key == "provider_references.item.provider_groups.item":
            if event == "start_map":
                ns = set()
                kind = tin = None
            elif event == "end_map":
                types[kind] += 1
                if kind == "ein" and ns and isinstance(tin, str):
                    for n in ns:
                        remaining.discard((group, tin, n))
        elif key == "provider_references.item.provider_groups.item.npi.item":
            if value in candidates:
                ns.add(value)
        elif key == "provider_references.item.provider_groups.item.tin.type":
            kind = value
        elif key == "provider_references.item.provider_groups.item.tin.value":
            tin = value
    require(complete, "Incomplete raw provider references")
    return {
        "reference_groups": total,
        "provider_group_types": dict(types),
        "expected_triples": len(wanted),
        "typed_exact_triples": len(wanted) - len(remaining),
    }


def verify_billing(db, root, info):
    wanted = set(
        db.execute(
            """select distinct provider_group_id,substr(org,2,2)||'-'||substr(org,4),npi::bigint from checked"""
        ).fetchall()
    )
    path = root / "archive/blobs" / RATE_SHA[:2] / (RATE_SHA + ".json.zst")
    h = hashlib.sha256()

    class Reader:
        used = 0

        def read(self, n):
            chunk = source.read(n)
            h.update(chunk)
            self.used += len(chunk)
            require(self.used <= info["tic"]["prefix_bytes"], "Reference size changed")
            return chunk

    with zstd.open(path, "rb") as source:
        summary = typed(Reader(), wanted)
    require(
        h.hexdigest() == info["tic"]["prefix_sha256"]
        and summary["reference_groups"] == info["tic"]["reference_count"],
        "Reference data changed",
    )
    return summary


def county_rows(db):
    return [
        {
            "network": name,
            "county": fips,
            "code": code,
            "role": role,
            "billing_ids": n,
            "clinician_npis": m,
        }
        for name, fips, code, role, n, m in db.execute("""select panel,county,code,role,count(distinct org),count(distinct npi)
            from checked group by all order by 1,2,3,4""").fetchall()
    ]


def review(root, shared, report, folder):
    require(digest(report) == REVIEW, "Changed group evidence")
    info = json.loads(report.read_bytes())
    require(
        info["tic"]["references_complete"] and not info["tic"]["invalid_groups"],
        "Incomplete references",
    )
    settings = root / "normalized/national-coverage/settings" / SETTINGS / RATE_SHA
    inputs = {
        k: settings / (k + ".parquet") for k in ("rates", "providers", "rate_providers")
    } | {
        "practices": root
        / "compact/national-practices-20261220-both/GA"
        / (RATE_SHA + ".parquet"),
        "catalog": root / "staging/broad-20261223/release/GA/plans.parquet",
        "addresses": folder / "addresses.parquet",
        "registry": root / "staging/national-providers-20261220/registry.parquet",
    }
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "160MB",
            "temp_directory": "",
            "preserve_insertion_order": "false",
        }
    ) as db:
        for key, path in inputs.items():
            if key != "registry":
                require(digest(path) == INPUTS[key], "Changed " + key)
            db.read_parquet(str(path)).create_view(key)
        matches = reconcile(root, shared, db, info)
        totals = check(db, info)
        geos = county_rows(db)
        registry_hash = digest(inputs["registry"])
        require(
            registry_hash
            == "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a",
            "Registry changed",
        )
        billing = verify_billing(db, root, info)
        require(
            0 < billing["expected_triples"] == billing["typed_exact_triples"],
            "Unverified EIN links " + str(billing),
        )
        return {
            "status": "hold_contract_scope_and_title_exception",
            "billing": billing,
            "county_links": geos,
            "new_price_matches": 0,
            "source": RATE_SHA,
            "settings": SETTINGS,
            "inputs": INPUTS,
            "directory_report_sha256": REVIEW,
            "plans": matches,
            "leads": totals,
            "registry_sha256": registry_hash,
            "filters": "CPT POS 11 outpatient professional negotiated FFS, no modifiers, one eligible rate per group, organization and county price agreement",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "shared", "report", "folder"):
        parser.add_argument(name, type=Path)
    print(json.dumps(review(**vars(parser.parse_args())), sort_keys=True, indent=2))

"""Audit Pennsylvania Highmark derived professional leads, never a verified price import."""

import gzip
import hashlib
import json
import re
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts import wa_lookup as wa
from scripts.broad_roster import ROLES
from scripts.marketplace_basket import basket
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

REPORT = Path(
    "/mnt/benefitpredict/reports/national-coordination/discovery/pa-pricing-v1-itv3g_27/audit.json"
)
PIN = "3a22a07f04a4b16e5ebbfd44bcba3cc0b1043f9ada38e16ec12031f2953012e6"
REGISTRY = REG / "registry.parquet"
REG_SHA = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"
LOCAL = {"328": "Keystone Health Plan West", "8010": "PremierBlue Shield"}
ZONES = {
    ("33709", "AC", "PAN004"): "328",
    ("33709", "AD", "PAN004"): "328",
    ("33709", "F", "PAN003"): "8010",
    ("79962", "Z", "PAN003"): "8010",
}


def leads(audit):
    rows = []
    for r in audit["links"]:
        if r["status"] != "ppo_professional_lead":
            continue
        pid = r["hios_id"]
        p = audit["plans"][pid]
        k = ZONES[(pid[:5], p["zone"], r["network"])]
        require(
            p["local_schedule"] == k
            and p["plan_type"] == "PPO"
            and p["cms"]["network"] == r["network"]
            and p["cms"]["service_area"] == r["service_area"]
            and r["year"] == "2027"
            and r["partial"] in ("0", "1")
            and bool(r["zips"]) == (r["partial"] == "1"),
            "Plan scope",
        )
        rows.append(
            (
                k,
                pid,
                r["county"],
                r["zips"],
                r["network"],
                p["zone"],
                r["prior_relation"],
            )
        )
    require(len(rows) == len({r[1:3] for r in rows}) == 770, "Plan county drift")
    return rows


def public_terms(entry, price):
    if (
        entry.get("negotiation_arrangement") != "ffs"
        or price.get("billing_class") != "professional"
        or price.get("negotiated_type") != "derived"
    ):
        return []
    if (
        price.get("billing_code_modifier")
        or price.get("setting") != "outpatient"
        or price.get("expiration_date") != "2027-01-01"
        or price.get("additional_information") not in (None, "null", "")
    ):
        return []
    code = entry["billing_code"]
    system = entry["billing_code_type"]
    if system != ("CPT" if code.isdigit() else "HCPCS"):
        return []
    pos = price.get("service_code", [])
    if len(pos) != 1 or not re.fullmatch(r"\d{2}", pos[0]):
        return []
    amount = Decimal(price["negotiated_rate"]) * 100
    if not amount.is_finite() or amount < 20 or amount != int(amount):
        return []
    return [
        (code, role, pos[0], int(amount))
        for role, mod, places in wa.rules(system, code)
        if not mod and pos[0] in places and pos[0] != "21"
    ]


def rates(path, codes):
    counts = Counter()
    pairs = []
    with gzip.open(path) as stream:
        for i, entry in enumerate(ijson.items(stream, "in_network.item")):
            for j, r in enumerate(entry["negotiated_rates"]):
                prices = r["negotiated_prices"]
                for p in prices:
                    require(
                        p["negotiated_type"] == "derived", "Unexpected negotiated type"
                    )
                    counts[p["billing_class"]] += 1
                if len(prices) != 1 or entry["billing_code"] not in codes:
                    continue
                p = prices[0]
                counts["basket"] += 1
                if not p.get("billing_code_modifier"):
                    counts["unmodified"] += 1
                for term in public_terms(entry, p):
                    counts["supported_terms"] += 1
                    for group in r["provider_references"]:
                        pairs.append((group, i, j, *term))
    return counts, pairs


def providers(path, name, wanted, refs):
    seen = set()
    located = set()
    with gzip.open(path) as stream:
        for entry in ijson.items(stream, "provider_references.item"):
            group = entry["provider_group_id"]
            require(
                group not in seen and entry["network_name"] == [name],
                "Ambiguous provider reference",
            )
            seen.add(group)
            if group not in wanted:
                continue
            for p in entry["provider_groups"]:
                tin = p["tin"]
                if tin["type"] != "ein" or not re.fullmatch(
                    r"\d{2}-?\d{7}", tin["value"]
                ):
                    continue
                org = hashlib.sha256(tin["value"].replace("-", "").encode()).hexdigest()
                for npi in p["npi"]:
                    if re.fullmatch(r"[12]\d{9}", str(npi)):
                        located.add((group, str(npi), org))
    require(len(seen) == refs and wanted <= seen, "Unresolved provider group")
    return sorted(located)


def index_proof(audit, listings):
    from compression import zstd

    ref = audit["indexes"]["378"]
    sha = ref["sha256"]
    data = zstd.decompress(
        (ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")).read_bytes()
    )
    require(hashlib.sha256(data).hexdigest() == sha, "378 index drift")
    index = json.loads(data)
    require(index["last_updated_on"] == "2026-11-25", "Index date")
    products = {pid[:10] for _, pid, *_ in listings}
    groups = defaultdict(set)
    for group in index["reporting_structure"]:
        for p in group["reporting_plans"]:
            if (
                p["plan_id"] not in products
                or p["plan_id_type"] != "hios"
                or p["plan_market_type"] != "individual"
            ):
                continue
            if p["issuer_name"] != "Highmark, Inc.":
                continue
            for code in LOCAL:
                if p["plan_name"] not in {
                    f"{title}:Highmark, Inc.:378{code.zfill(9)}"
                    for title in ("DIRECT PAY", "HDHP PPO BLUE-DIRECT PAY")
                }:
                    continue
                files = [
                    f["location"]
                    for f in group["in_network_files"]
                    if f["description"] == "Local In-Network Negotiated Rates File"
                ]
                require(
                    sorted(files) == [r["378"]["url"] for r in audit["parts"][code]],
                    "Local file sequence changed",
                )
                groups[p["plan_id"]].add(code)
    require(
        products == groups.keys() and all(v == LOCAL.keys() for v in groups.values()),
        "Both schedules required for review",
    )
    return sorted(products)


def populate(db, table, rows):
    # Batch column vectors and expand in lockstep.
    require(rows, "Empty " + table)
    columns = list(map(list, zip(*rows, strict=True)))
    db.execute(
        f"insert into {table} select " + ",".join(["unnest(?)"] * len(columns)), columns
    )


def build():
    require(hashfile(REPORT) == PIN and hashfile(REGISTRY) == REG_SHA, "Input drift")
    audit = json.loads(REPORT.read_bytes())
    listings = leads(audit)
    codes = {r[0] for r in basket()}
    report = {
        "private": True,
        "audit_sha": PIN,
        "registry_sha": REG_SHA,
        "parts": {},
        "verified": 0,
    }
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "400MB", "max_temp_directory_size": "0GB"}
    ) as db:
        q = db.execute
        q(
            "create temp table plans(panel varchar,pid varchar,county varchar,zips varchar,network varchar,zone varchar,prior_relation varchar)"
        )
        populate(db, "plans", listings)
        q(
            "create temp table terms(panel varchar,part_sha varchar,g bigint,item int,entry int,code varchar,role varchar,pos varchar,cents int)"
        )
        q(
            "create temp table roster(panel varchar,part_sha varchar,g bigint,npi varchar,org varchar)"
        )
        for k, label in LOCAL.items():
            for part in audit["parts"][k]:
                source = part["378"]
                sha = source["sha256"]
                path = ROOT / "archive/blobs" / sha[:2] / (sha + ".gz")
                require(
                    hashfile(path) == sha
                    and part["header"] == label
                    and part["updated"] == "2026-11-16"
                    and "/378/pa/inbound/local/" in source["url"],
                    "Source drift",
                )
                counts, pairs = rates(path, codes)
                if source["part"] != 1:
                    require(
                        counts["institutional"]
                        and not counts["professional"]
                        and not pairs,
                        "Unexpected professional exposure",
                    )
                else:
                    require(
                        counts["professional"]
                        and not counts["institutional"]
                        and pairs,
                        "Mixed setting",
                    )
                    members = providers(
                        path, label, {r[0] for r in pairs}, part["references"]
                    )
                    populate(db, "terms", [(k, sha, *r) for r in pairs])
                    populate(db, "roster", [(k, sha, *r) for r in members])
                    counts.update(
                        active_group_candidates=len({r[0] for r in members}),
                        roster_rows=len(members),
                    )
                report["parts"][sha] = {
                    "schedule": k,
                    "url": source["url"],
                    "counts": dict(counts),
                }
        q("create temp table taxonomy(role varchar,prefix varchar)")
        populate(
            db, "taxonomy", [(role, p) for role, items in ROLES.items() for p in items]
        )
        q(
            """create temp table registry as select npi,kind,county,postal,unnest(string_split(tax,' ')) specialty
    from read_parquet(?) semi join roster using(npi)
    where state='PA' and county is not null and postal is not null""",
            [str(REGISTRY)],
        )
        q("""create temp table nearby as select distinct panel,npi,kind,county,postal,part_sha,g,org,role
   from registry join taxonomy on starts_with(specialty,prefix) join roster using(npi)""")
        q(
            """create temp table exact as select distinct * from nearby join terms using(panel,part_sha,g,role)"""
        )
        q("""create temp table usable as select * from exact
   window w as (partition by panel,part_sha,org,npi,county,code,role,pos) qualify min(cents) over w=max(cents) over w""")
        for name in ("exact", "usable"):
            report[name] = q(
                f"select count(*),count(distinct npi),count(distinct county),count(distinct code) from {name}"
            ).fetchone()
        q("""create temp table matched as select distinct p.panel,p.county,p.zips,r.* exclude(panel,county)
   from (select distinct panel,county,zips from plans) p join usable r using(panel,county)
   where p.zips='' or list_contains(string_split(p.zips,' '),r.postal)""")
        q("""create temp table witnesses as select *, 'derived' as basis, 'professional' as billing_class, 'outpatient' as setting,
    date '2026-11-16' as snapshot,date '2027-01-01' as expires, false as verified
    from matched where kind='1'
    qualify row_number() over (partition by panel,county,zips,code,role,pos order by npi,org,g,item,entry)=1""")
        for name in ("matched", "witnesses"):
            report[name] = (
                q(f"""select panel,count(distinct (pid,county)),count(distinct (pid,county,code)),count(distinct pid),count(distinct county),count(distinct code),
    count(distinct (pid,county)) filter(zips<>''),count(distinct (pid,county)) filter(code='99213')
    from plans join {name} using(panel,county,zips) group by 1 order by 1""").fetchall()
            )
        report["witnesses_rows"] = q("select count(*) from witnesses").fetchone()[0]
        print({k: v for k, v in report.items() if k != "parts"}, flush=True)

        report["index"] = audit["indexes"]["378"]
        report["products_with_both_schedules"] = index_proof(audit, listings)
        report["group_scope"] = {
            k: {
                "professional_part": 1,
                "institutional_exclusions": [2, 3],
                "required_name": v,
            }
            for k, v in LOCAL.items()
        }
        report["matched_fields"] = [
            "panel",
            "candidate_pairs",
            "candidate_pair_codes",
            "plans",
            "counties",
            "codes",
            "partial_pairs",
            "office_99213_pairs",
        ]
        report["matched_scope"] = "includes organization witnesses"
        report["witnesses_scope"] = (
            "one active person NPI sample per schedule/county/ZIP scope/code/role/POS. All rows are derived. No provider participation confirmed."
        )
        report["ambiguity"] = (
            "Both schedules occur per product. Regional choice relies on filing zones and prior CMS network mappings. A county witness alone cannot distinguish them."
        )
        report["unsupported"] = q(
            """select panel,county,count(*) from plans anti join witnesses using(panel,county,zips) group by 1,2 order by 1,2"""
        ).fetchall()
        report["unsupported_fields"] = ["panel", "county", "pairs"]
        report["status_split"] = q(
            """select prior_relation,count(distinct (pid,county)) from plans semi join witnesses using(panel,county,zips) group by 1 order by 1"""
        ).fetchall()
        report["provider_group_collisions"] = q(
            "select count(*) from (select g from roster group by g having count(distinct panel)>1)"
        ).fetchone()[0]
        report["joined_schedule_overlap"] = q(
            """select count(distinct(a.npi,a.county,a.code,a.role,a.pos)),count(distinct(a.npi,a.county,a.code,a.role,a.pos)) filter(a.cents<>b.cents) from usable a join usable b using(npi,county,code,role,pos) where a.kind='1' and a.panel='328' and b.panel='8010'"""
        ).fetchone()
        require(
            report["witnesses"]
            == [
                ("328", 364, 10332, 28, 26, 132, 0, 266),
                ("8010", 350, 16632, 28, 25, 136, 14, 280),
            ],
            "Witness drift",
        )
        print(
            report["unsupported"],
            report["status_split"],
            report["provider_group_collisions"],
            report["joined_schedule_overlap"],
        )
        with reservation(5000000) as root:
            out = Path(
                tempfile.mkdtemp(
                    prefix="pa-highmark-derived-",
                    dir=data_directory(root / "staging/national-coverage"),
                )
            )
            q(
                "copy (select * from plans order by all) to ? (compression zstd)",
                [str(out / "leads.parquet")],
            )
            q(
                "copy (select * exclude(org) from witnesses order by all) to ? (compression zstd)",
                [str(out / "witnesses.parquet")],
            )
            report["files"] = {p.name: hashfile(p) for p in out.iterdir()}
            (out / "report.json").write_text(json.dumps(report, indent=2))
            print(out, hashfile(out / "report.json"))


if __name__ == "__main__":
    build()

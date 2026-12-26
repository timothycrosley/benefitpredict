"""CommunityCare Oklahoma private replay. Keep unmatched generic HMO fees out of plan prices."""

import csv
import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.broad_roster import ROLES, wa
from scripts.national_breadth import STAGE
from scripts.national_prices import BASE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

REVIEW = ROOT / "reports/national-coordination/discovery/ok-98905-v1-7whosa10"
REVIEW_SHA = "a5d3d85821b53e8bb7d0640a18cd90018645764118ba9ae694dd1da990a9d4d3"
TERMS_SHA = "8a809cbc4690027822f7b32a7523fd3f2e3d898f268cb82f3b4232e2e25c289c"
LEADS_SHA = "cf1b4f3e21cd4478c5add7e1837c105b4ff8a1afc8937ed16a0ae676e604704b"
CATALOG_SHA = "92a7814b511ce2bb934e9641afea242293a82e163e8bb28bf7098e741ab824a6"
TIER = "PREFFERED"


def reason(plan, network, title, names):
    if network == "OKN004" or plan.startswith("98905OK035"):
        return "DPC terms unverified"
    if plan == "98905OK0340005":
        return "issuer spelling conflict"
    if names != {title}:
        return "issuer feed marketing name conflict"
    return "generic network only"


def checked(path, sha):
    require(hashfile(path) == sha, "Input changed: " + path.name)
    return path


def source_groups(path):
    # Read the bounded provider header. The separately pinned discovery
    # receipt already compared all relevant rate terms in the full member.
    with ZipFile(path) as z:
        (member,) = z.infolist()
        require(member.file_size == 7861618815, "Unexpected member")
        with z.open(member) as f:
            raw, sep, _ = f.read(750000).partition(b'"in_network"')
    require(sep, "Missing references")
    info = json.loads(raw.rstrip().rstrip(b",") + b"}")
    require(
        info["plan_id_type"] == "ein"
        and info["plan_market_type"] == "individual"
        and info["plan_name"] == "HMO"
        and info["last_updated_on"] == "2026-12-07",
        "Scope changed",
    )
    seen = {}
    for ref in info["provider_references"]:
        (group,) = ref["provider_groups"]
        (npi,) = group["npi"]
        tin = group["tin"]
        key = str(ref["provider_group_id"])
        require(
            key not in seen
            and ref["network_name"] == ["CommunityCare Network"]
            and tin["type"] == "ein"
            and re.fullmatch(r"[0-9]{9}", tin["value"]),
            "Non-generic group or invalid billing",
        )
        seen[key] = (str(npi), "t" + tin["value"])
    require(len(seen) == 1378, "Missing references")
    return seen


def audit(d, folder, directory):
    review = json.loads(checked(REVIEW / "review.json", REVIEW_SHA).read_bytes())
    terms = json.loads(checked(REVIEW / "terms.json", TERMS_SHA).read_bytes())
    leads = checked(folder / "verified.csv", LEADS_SHA)
    tic = review["tic_leads"]
    sha = tic["archive"][1]
    (signature,) = terms["signatures"]
    require(
        terms["sha256"] == sha
        and terms["raw_group_code_amount_rows"]
        == terms["normalized_group_code_amount_rows"]
        == signature["count"]
        == 31106
        and not terms["raw_only"]
        and not terms["normalized_only"]
        and signature["service"] is None
        and signature["modifiers"] is None
        and signature["setting"] == "outpatient"
        and signature["basis"] == "fee schedule"
        and signature["class"] == "professional"
        and signature["arrangement"] == "ffs"
        and signature["expires"] == "9999-12-31",
        "Fee replay drift",
    )
    groups = source_groups(
        checked(ROOT / "archive/blobs" / sha[:2] / (sha + ".zip"), sha)
    )
    plans = review["sources"]["plans"]
    names = defaultdict(set)
    for r in json.loads(
        checked(ROOT / "raw/parity20" / plans[0], plans[2]).read_bytes()
    ):
        if (
            2027 in r["years"]
            and r["plan_id_type"] == "HIOS-PLAN-ID"
            and r["network"] == [{"network_tier": TIER}]
        ):
            names[r["plan_id"]].add(" ".join(r["marketing_name"].split()))
    areas = {}
    for network, panel in review["panels"].items():
        for pid, spec in panel["plans"].items():
            require(pid.startswith(panel["product"]), "Product conflict")
            for county in panel["fips"]:
                areas[pid, county] = (
                    network,
                    spec["name"],
                    reason(pid, network, spec["name"], names[pid]),
                )
    catalog = checked(STAGE / "OK/plans.parquet", CATALOG_SHA)
    current = d.execute(
        "select distinct plan_id,county,name from read_parquet(?) where year=2027 and starts_with(plan_id,'98905OK')",
        [str(catalog)],
    ).fetchall()
    require(
        len(areas) == len(current) == 371
        and all(areas[p, c][1] == title for p, c, title in current),
        "County mismatch",
    )
    sources = review["sources"]
    sites = set()
    for item in json.loads(checked(directory, sources["providers"][2]).read_bytes()):
        if item["type"] != "INDIVIDUAL" or item["last_updated_on"] != "2026-12-03":
            continue
        ids = {
            r["plan_id"]
            for r in item["plans"]
            if r["network_tier"] == TIER
            and r["plan_id_type"] == "HIOS-PLAN-ID"
            and 2027 in r["years"]
        }
        for a in item["addresses"]:
            if a["state"] == "OK" and a.get("address"):
                sites.update(
                    (str(item["npi"]), a["city"].upper().strip(), a["zip"][:5], p)
                    for p in ids
                )
    entries = []
    with leads.open() as f:
        for r in csv.DictReader(f):
            pid, county = r["plan_id"], r["county"]
            network, _, hold = areas[pid, county]
            npi, org = groups[r["provider_group_id"]]
            require(
                npi == r["npi"]
                and (npi, r["city"], r["postal"], pid) in sites
                and network == r["network"]
                and r["directory_tier"] == TIER
                and r["directory_date"] == "2026-12-03"
                and r["year"] == "2027"
                and r["state"] == "OK",
                "Membership mismatch",
            )
            require(
                not r["service_code"]
                and not r["modifier"]
                and r["basis"] == "fee schedule"
                and r["code"] in tic["codes"]
                and r["setting"] == "outpatient"
                and r["billing_class"] == "professional"
                and r["expires"] == "9999-12-31"
                and r["arrangement"] == "ffs",
                "Wrong terms",
            )
            require(
                any(
                    role == r["role"] and not mod and wa.web._pos_ok("", pos)
                    for role, mod, pos in wa.rules("CPT", r["code"])
                ),
                "Unrecognized role",
            )
            entries.append(
                (
                    pid,
                    county,
                    network,
                    r["code"],
                    r["role"],
                    int(r["provider_group_id"]),
                    npi,
                    r["city"],
                    r["postal"],
                    int(r["cents"]),
                    org,
                    hold,
                )
            )
    q = d.execute
    q(
        "create temp table candidate(plan_id varchar,county varchar,network varchar,code varchar,role varchar,provider_group_id bigint,npi varchar,city varchar,postal varchar,cents bigint,org varchar,hold varchar)"
    )
    d.executemany("insert into candidate values(?,?,?,?,?,?,?,?,?,?,?,?)", entries)
    for table, digest in tic["normalized"].items():
        file = (
            BASE / "OK" / (sha + ".parquet")
            if table == "practices"
            else ROOT / "normalized/national-20261220" / sha / (table + ".parquet")
        )
        d.read_parquet(checked(file, digest)).create_view(table)
    d.read_parquet(checked(REG / "registry.parquet", review["registry"])).create_view(
        "registry"
    )
    q("create temp table allowed(role varchar,prefix varchar)")
    d.executemany(
        "insert into allowed values(?,?)",
        [(role, prefix) for role in {x[4] for x in entries} for prefix in ROLES[role]],
    )
    q("""create temp table qualified as
      select distinct npi,county,postal,city,role from (
       select npi,county,postal,upper(trim(city))city,unnest(string_split(tax,' ')) specialty
       from registry semi join candidate using(npi)where kind='1' and state='OK') join allowed on starts_with(specialty,prefix)""")
    q(
        """create temp table priced as
        with compatible as (select rate_group_id,billing_code code,round(negotiated_rate*100)::bigint cents from rates
        where billing_code_type='CPT' and billing_code in (from unnest(?)) and billing_class='professional' and negotiated_type='fee schedule'
          and modifiers='' and service_codes='' and isfinite(negotiated_rate) and negotiated_rate>=0.20 and abs(negotiated_rate*100-round(negotiated_rate*100))<1e-7)
        select distinct provider_group_id,npi,'t'||tin org,code,cents from providers join rate_providers using(provider_group_id)
        join compatible using(rate_group_id)
        qualify min(cents)over(partition by tin,code)=max(cents)over(partition by tin,code)""",
        [tic["codes"]],
    )
    q("""create temp table confirmed as from candidate semi join qualified using(npi,county,postal,city,role)
      semi join priced using(provider_group_id,npi,org,code,cents) semi join
       (select org,county,upper(trim(city))city,role,code,cents from practices where modifier='' and basis='fee schedule'
       qualify min(cents)over(partition by org,county,code,role)=max(cents)over(partition by org,county,code,role))
       using(org,county,city,role,code,cents)""")
    require(
        q("select count(*) from confirmed").fetchone() == (len(entries),),
        "Missing witness",
    )
    counts = q("""select network,hold,count(*) witnesses,count(distinct plan_id) plans,count(distinct(plan_id,county)) offerings,
        count(distinct(plan_id,county,code)) services from confirmed group by all order by all""")
    summary = [
        dict(zip([c[0] for c in counts.description], r, strict=True))
        for r in counts.fetchall()
    ]
    return {
        "inputs": [REVIEW_SHA, TERMS_SHA, LEADS_SHA, CATALOG_SHA, sha],
        "reason": "insufficient matching evidence",
        "source": tic["archive"][0],
        "summary": summary,
        "eligible_plan_prices": 0,
        "scope": "Unassigned issuer fees only. Outpatient, missing POS. No HIOS product-specific price or site assertion.",
    }


def run(folder, directory):
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB", "memory_limit": "900MB"}
    ) as d:
        report = audit(d, folder, directory)
    print(report["summary"], flush=True)
    with reservation(1000000):
        out = Path(
            tempfile.mkdtemp(
                prefix="communitycare-ok-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        (out / "holds.json").write_text(json.dumps(report, indent=2))
        print(out, flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

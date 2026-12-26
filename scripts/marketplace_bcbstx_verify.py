"""Check the actual negotiated amount and the named clinician in each HCSC group."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from scripts.broad_roster import ROLES
from scripts.marketplace_bcbstx import IDX, MANIFEST, PANELS
from scripts.marketplace_bcbstx_rates import cache, codes
from scripts.national_breadth import STAGE
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

TX = STAGE / "TX"
ORG = "a3ce03da29ea4fcb31bc65bf8e1ee0d1686b58e3bf6f1d3e89c85f1607feb53e"


def terms(d):
    q = d.execute
    # One price per rate group only. Reject missing provider references,
    # mixed amounts, future-inapplicable rates and ambiguous setting codes.
    q(
        """create temp table terms as
       with singletons as (from rates qualify count(*) over(partition by rate_group_id)=1)
       select rate_group_id,billing_code code,round(negotiated_rate*100)::bigint cents,
         service_codes,expiration_date::date expires
       from singletons anti join held using(rate_group_id)
       where billing_class='professional' and negotiated_type='negotiated'
       and negotiation_arrangement='ffs' and setting='outpatient' and modifiers=''
       and billing_code in (from unnest(?)) and (billing_code_type='HCPCS'
         or (billing_code_type='CPT' and regexp_full_match(billing_code,'[0-9]{5}')))
       and negotiated_rate>=0.2 and isfinite(negotiated_rate)
       and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7
       and try_cast(expiration_date as date)>=date '2027-01-01'""",
        [codes()],
    )
    settings = []
    for code, pos in q("select distinct code,service_codes from terms").fetchall():
        for role, mode, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code):
            if mode == "" and pos and set(pos.split(",")) & set(places):
                settings.append((code, pos, role))
    q("create temp table settings(code varchar,service_codes varchar,role varchar)")
    if settings:
        d.executemany("insert into settings values(?,?,?)", settings)
    q(
        """create temp table applicable as select distinct * from terms join settings using(code,service_codes)"""
    )


def evidence(d, panel, directory, identity, plans):
    q = d.execute
    _, _, _, network, sha = PANELS[panel]
    q(
        """create temp table catalog as select distinct plan_id,county,network from read_parquet(?)
        where year=2027 and network=? and plan_id in (from unnest(?))""",
        [str(TX / "plans.parquet"), network, plans],
    )
    require(
        q("select count(distinct plan_id) from catalog").fetchall() == [(len(plans),)],
        "Missing plans",
    )
    q(
        """create temp table practices as
      select county,provider_id,city,substring(org,2)::bigint ein
      from read_parquet(?) semi join catalog using(county) where regexp_full_match(org,'t[0-9]{9}')""",
        [str(identity)],
    )
    q(
        """create temp table target as select x.code,x.county,x.provider_id,x.role,x.cents[1] cents
       from read_parquet(?) x semi join catalog using(network,county) where x.network=?
        and x.basis='negotiated' and x.scope='single network' and x.sources=[?] and len(x.cents)=1
        and x.modifier='' and x.snapshot=date '2026-11-16' and x.code in (from unnest(?))""",
        [str(TX / "prices.parquet"), network, sha, codes()],
    )
    q(
        """create temp table registered as select distinct r.npi::bigint npi,r.county,r.postal,r.tax,
         upper(trim(r.city)) city,r.kind,dir.as_of,dir.shard
       from read_parquet(?) r left join (
          select npi,city,postal,as_of,shard from read_parquet(?) where panel=? and kind='INDIVIDUAL'
          qualify row_number() over(partition by npi,city,postal order by as_of desc,shard)=1
       ) dir on r.npi=dir.npi and r.postal=dir.postal and upper(trim(r.city))=dir.city
       semi join catalog c on r.county=c.county
       where r.state='TX' and regexp_full_match(r.npi,'1[0-9]{9}')""",
        [str(REG / "registry.parquet"), str(directory), panel],
    )
    q(
        """create temp table groups_used as select distinct provider_group_id from rate_providers semi join applicable using(rate_group_id)"""
    )
    q("""create temp table members as
       select distinct provider_group_id,replace(tin,'-','')::bigint ein,npi::bigint npi
       from providers semi join groups_used using(provider_group_id)
       where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
       and regexp_full_match(npi,'1[0-9]{9}')""")
    # Keep the Washington specialty denominator even if some NPIs lack
    # corroborating listings. Only count participating, local individuals.
    q("""create temp table roster as select distinct ein,npi,p.county,p.provider_id,tax,kind,r.as_of,r.shard,
           r.city=upper(trim(p.city)) city_match
        from (select distinct ein,npi from members) m join registered r using(npi)
        join practices p using(county,ein)""")
    match_roster(d, panel)


def match_roster(d, panel):
    # Apply entity restrictions to tokens before selecting a witness. Keep
    # every roster member in the practice denominator, including nonmatches.
    q = d.execute
    q("create temp table prefixes(role varchar,prefix varchar)")
    roles = {r[0] for r in q("select distinct role from applicable").fetchall()}
    d.executemany(
        "insert into prefixes values(?,?)",
        [(role, k) for role in roles for k in ROLES[role]],
    )
    q("""create temp table roles as with types as (select kind,tax,unnest(string_split(tax,' ')) code from (select distinct kind,tax from roster))
        select distinct kind,tax,role from types join prefixes on starts_with(code,prefix)
        where kind='2' or not starts_with(code,'282N')""")
    q("""create temp table matched as
        with all_members as (select *,count(*) over(partition by county,provider_id) size,
          bool_or(kind='2' and regexp_matches(tax,'332B|335E|3336|261QS12')) over(partition by county,provider_id) supplier,
          countif(kind='1') over(partition by county,provider_id) persons from roster),
        acceptable as (select *,count(*) over(partition by county,provider_id,role) hits from all_members join roles using(kind,tax))
        select npi,ein,county,provider_id,as_of,shard,role
        from acceptable where (hits>=3 or (role not in ('imaging','mammo') and hits>=size*0.2))
          and (role not in ('dme','cpap','brace') or supplier or persons<=12)
          and kind='1' and as_of is not null and city_match""")
    print(
        panel,
        "roster",
        q(
            "select count(*),count(distinct npi),count(distinct (county,provider_id)) from matched"
        ).fetchall(),
        flush=True,
    )
    q("""create temp table supported as select code,county,provider_id,role,cents,npi,as_of,shard,rate_group_id,provider_group_id,expires,service_codes
        from (select * from target t join matched m using(county,provider_id,role)) a
        join members b using(ein,npi)
        join applicable c using(code,cents,role)
        semi join rate_providers using(provider_group_id,rate_group_id)
        qualify row_number() over(partition by code,county,provider_id,role,cents order by npi,expires desc,rate_group_id,provider_group_id)=1""")
    q("""create temp table units as select 'TX' as state,plan_id,county,network,code,role,count(distinct provider_id) practices
      from supported join catalog using(county) group by all""")
    print(
        panel,
        q("""select count(distinct plan_id), count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
      count(distinct (plan_id,county,code)) filter(practices>=3),count(distinct (plan_id,county)) filter(code='99213')
      from units""").fetchall(),
        flush=True,
    )


def run(folder, identity):
    proof = json.loads((folder / "evidence.json").read_bytes())
    directory = folder / "directory.parquet"
    require(
        proof["manifest"] == MANIFEST
        and proof["index"] == IDX
        and hashfile(directory) == proof["directory"],
        "Input drift",
    )
    require(hashfile(identity) == ORG, "Identity drift")
    hashes = json.loads((TX / "data.json").read_bytes())["sha256"]
    for name, h in hashes.items():
        require(hashfile(TX / name) == h, "Release drift")
    with reservation(200_000_000):
        out = Path(
            tempfile.mkdtemp(
                prefix="bcbstx-verification-",
                dir=data_directory(ROOT / "reports/national-discovery"),
            )
        )
        print(out, flush=True)
    for panel in ["BFT", "BAV"]:
        source = cache(panel)
        with duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "4GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            for name in ["providers", "rate_providers", "rates", "held"]:
                d.read_parquet(source / (name + ".parquet")).create_view(name)
            terms(d)
            plans = [
                k
                for k, r in proof["plans"].items()
                if r["panel"] == panel and not r["hold"]
            ]
            evidence(d, panel, directory, identity, plans)
            with reservation(200_000_000):
                for table in ("supported", "units", "catalog"):
                    d.execute(
                        "copy (from "
                        + table
                        + " order by all) to ? (compression zstd)",
                        [str(out / (panel + "-" + table + ".parquet"))],
                    )
                (out / (panel + "-evidence.json")).write_text(
                    json.dumps(
                        {
                            "panel": panel,
                            "plans": plans,
                            "network": PANELS[panel][3],
                            "link": "product level, corroborated plan tier and clinician",
                            "source": str(source),
                            "identity": ORG,
                            "release": hashes,
                            "directory": str(folder),
                            "directory_sha256": proof["directory"],
                            "files": {
                                p.name: hashfile(p)
                                for p in out.glob(panel + "-*.parquet")
                            },
                        },
                        indent=2,
                    )
                )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

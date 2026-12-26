"""Corroborate existing Florida Blue professional rates using exact-plan OPD listings."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from scripts.broad_roster import ROLES
from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_floridablue_rates import PANELS, cache
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

ORG = "05d1da5ee9af31d2bbc44bfa6acc8b6affc8f3004a6517020732ec50338dd135"
OPD = "3012d2a238508e7dd7d8de106fe205f8e7289a47be14af582a4f4f57a4786520"


def terms(d):
    d.execute("""create temp table allowed(code varchar,role varchar,prefix varchar)""")
    d.executemany(
        "insert into allowed values (?,?,?)",
        [
            (code, role, prefix)
            for code in codes()
            for role, mode, places in wa.rules(
                "CPT" if code.isdigit() else "HCPCS", code
            )
            if mode == "" and places and wa.web._pos_ok("CSTM-00", places)
            for prefix in ROLES[role]
        ],
    )
    d.execute("""create temp table applicable as
        with singleton as (from rates qualify count(*) over(partition by rate_group_id)=1)
        select rate_group_id,code,role,round(negotiated_rate*100)::bigint cents,service_codes,setting,
          expiration_date::date expires,billing_class,modifiers,negotiation_arrangement,negotiated_type
        from singleton join (select distinct code,role from allowed) on billing_code=code
        where billing_class='professional' and negotiation_arrangement='ffs' and negotiated_type='negotiated'
          and setting='both' and service_codes='CSTM-00' and modifiers=''
          and (billing_code_type='HCPCS' or (billing_code_type='CPT' and regexp_full_match(code,'[0-9]{5}')))
          and isfinite(negotiated_rate) and negotiated_rate>=0.2
          and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7
          and try_cast(expiration_date as date)>=date '2027-01-01'""")


def match(d, state="FL"):
    q = d.execute
    q(
        """create temp table panel as
       select distinct provider_group_id,provider_id,npi,r.county,r.postal,upper(trim(r.city)) city,r.tax
       from providers p join registered r using(npi)
       join identity_map i on i.org='t'||replace(p.tin,'-','') and i.county=r.county
          and upper(trim(i.city))=upper(trim(r.city))
       where tin_type='ein' and regexp_full_match(p.tin,'[0-9]{2}-?[0-9]{7}')
         and r.kind='1' and r.state=? and regexp_full_match(npi,'1[0-9]{9}')""",
        [state],
    )
    q("""create temp table listed as
       select distinct npi,postal,city,county,plan_id,as_of,shard
       from directory join (select distinct npi,postal,city,county from panel) using(npi,postal,city)
         semi join catalog using(plan_id,county)
       where kind='INDIVIDUAL' and tier='PREFERRED' and as_of between date '2025-12-25' and date '2026-12-25'
       qualify row_number() over(partition by npi,postal,city,county,plan_id order by as_of desc,shard)=1""")
    # Panel contains individuals only. Remove hospital taxonomy tokens
    # before ranking witnesses, preserving any independent specialty match.
    q("""create temp table qualified as
       with specialties as (select tax,unnest(string_split(tax,' ')) specialty from (select distinct tax from panel))
       select distinct provider_group_id,provider_id,npi,county,postal,city,role from panel
       join (select distinct tax,role from specialties join (select distinct role,prefix from allowed)
          on starts_with(specialty,prefix) where not starts_with(specialty,'282N')) using(tax)
       semi join listed using(npi,county,postal,city)""")
    q("""create temp table supported as
       with compatible as (
          from qualified join rate_providers using(provider_group_id)
          join applicable using(rate_group_id,role)
          semi join target using(county,provider_id,role,code,cents))
       select * from compatible join listed using(npi,county,postal,city)
       qualify row_number() over(partition by plan_id,county,code,role,provider_id,cents
           order by npi,expires desc,rate_group_id,provider_group_id,shard)=1""")
    q(
        """create temp table units as
       select ? as state,plan_id,county,network,code,role,count(distinct provider_id) practices
       from supported join catalog using(plan_id,county) group by all""",
        [state],
    )


def run(folder, identity, stage):
    require(
        hashfile(identity) == ORG and hashfile(folder / "evidence.json") == OPD,
        "Input drift",
    )
    proof = json.loads((folder / "evidence.json").read_bytes())
    hashes = json.loads((stage / "snapshot.json").read_bytes())["sha256"]
    for base, files in [(stage, hashes), (folder, proof["hashes"])]:
        require(
            all(hashfile(base / file) == sha for file, sha in files.items()),
            "Artifact drift",
        )
    registry = REG / "registry.parquet"
    registry_hash = hashfile(registry)
    out = None
    for tag, (_, _, _, network, sha) in PANELS.items():
        source = cache(tag)
        with duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "2300MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            q = d.execute
            for table in ["providers", "rate_providers", "rates"]:
                d.read_parquet(source / (table + ".parquet")).create_view(table)
            d.read_parquet(folder / "addresses.parquet").create_view("directory")
            d.read_parquet(identity).create_view("identity_map")
            d.read_parquet(registry).create_view("registered")
            q(
                """create temp table catalog as select distinct plan_id,county,network from read_parquet(?)
             semi join (from read_parquet(?) where year=2027 and evidence='network-name match') using(plan_id,county,network)
             where panel=? and network=?""",
                [
                    str(folder / "catalog.parquet"),
                    str(stage / "plans.parquet"),
                    tag,
                    network,
                ],
            )
            q(
                """create temp table target as select county,provider_id,role,code,cents[1] cents from read_parquet(?)
              semi join catalog using(county,network) where network=? and scope='single network' and basis='negotiated'
              and sources=[?] and len(cents)=1 and modifier='' and snapshot=date '2026-11-02' and code in (from unnest(?))""",
                [str(stage / "prices.parquet"), network, sha, codes()],
            )
            terms(d)
            match(d)
            print(
                tag,
                q("""select count(distinct plan_id),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
               count(distinct (plan_id,county,code)) filter(practices>=3),count(distinct npi),count(distinct provider_id)
               from supported join units using(plan_id,county,code,role)""").fetchall(),
                flush=True,
            )
            with reservation(200_000_000):
                if out is None:
                    out = Path(
                        tempfile.mkdtemp(
                            prefix="floridablue-verification-",
                            dir=data_directory(ROOT / "reports/national-discovery"),
                        )
                    )
                    print(out, flush=True)
                for table in ["units", "supported", "catalog"]:
                    q(
                        "copy (from "
                        + table
                        + " order by all) to ? (compression zstd)",
                        [str(out / (tag + "-" + table + ".parquet"))],
                    )
                (out / (tag + "-evidence.json")).write_text(
                    json.dumps(
                        {
                            "network": network,
                            "sha256": sha,
                            "source": str(source),
                            "directory": str(folder),
                            "directory_hash": OPD,
                            "identity": ORG,
                            "registry": registry_hash,
                            "stage": str(stage),
                            "candidate": hashes,
                            "link": "product-level prices corroborated by plan-specific participation, universal POS",
                            "files": {
                                p.name: hashfile(p)
                                for p in out.glob(tag + "-*.parquet")
                            },
                        },
                        indent=2,
                    )
                )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

"""Audit BCBSTX institutional amounts separately from office rates and direct plan links."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from scripts.marketplace_bcbstx import PANELS
from scripts.marketplace_bcbstx_rates import cache, codes
from scripts.marketplace_hospital_counties import INPUTS
from scripts.marketplace_outpatient import same_street
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def hospital_roles():
    # The two Texas sources declare outpatient setting without a POS list.
    # Accept only services for which the hospital setting would be valid.
    for code in codes():
        for role, mode, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code):
            if (
                not mode
                and "22" in places
                and any(
                    "282N00000X".startswith(x) for x in (wa.web.WHO | wa.EXTRA)[role]
                )
            ):
                yield (code, role)


def match_rates(d):
    q = d.execute
    q("""create or replace temp table institutional as
        with singleton as (from rates qualify count(*) over(partition by rate_group_id)=1)
        select rate_group_id,billing_code code,role,round(negotiated_rate*100)::bigint cents,
          expiration_date::date expires,service_codes,modifiers,setting,negotiated_type basis,billing_class,negotiation_arrangement
         from singleton join rules on billing_code=rules.code anti join held using(rate_group_id)
         where billing_class='institutional' and negotiated_type='negotiated' and negotiation_arrangement='ffs'
          and setting='outpatient' and modifiers='' and service_codes=''
          and (billing_code_type='HCPCS' or (billing_code_type='CPT' and regexp_full_match(billing_code,'[0-9]{5}')))
          and isfinite(negotiated_rate) and negotiated_rate>=0.20
          and abs(round(negotiated_rate*100)-negotiated_rate*100)<1e-7
          and try_cast(expiration_date as date)>=date '2027-01-01'""")
    q("""create or replace temp table billing as select distinct provider_group_id,npi,tin,business_name
        from providers semi join sites using(npi) semi join
        (from rate_providers semi join institutional using(rate_group_id)) using(provider_group_id)
        where tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')""")
    # Some provider groups in these files bill under an individual clinician
    # despite listing a hospital NPI. Require the registry legal name too.
    q("""create or replace temp table matched as
        select distinct s.*,b.provider_group_id,b.tin,b.business_name,i.*
        from sites s join billing b using(npi) join rate_providers using(provider_group_id)
        join institutional i using(rate_group_id)
        where regexp_replace(upper(b.business_name),'[^A-Z0-9]','','g')=
              regexp_replace(upper(s.organization),'[^A-Z0-9]','','g')
          and length(trim(s.organization))>=4 and not regexp_matches(lower(s.organization),'veterans|vamc|unknown')
        qualify count(distinct (b.tin,i.cents)) over(partition by s.ccn,i.code,i.role)=1""")


def review(d, panel, verify, cross):
    q = d.execute
    network, sha = PANELS[panel][-2:]
    proof = json.loads((verify / (panel + "-evidence.json")).read_bytes())
    directory = Path(proof["directory"]) / "directory.parquet"
    require(
        hashfile(directory) == proof["directory_sha256"]
        and proof["network"] == network,
        "Directory drift",
    )
    name = panel + "-catalog.parquet"
    require(hashfile(verify / name) == proof["files"][name], "Plan drift")
    q("insert into plans select * from read_parquet(?)", [str(verify / name)])
    src = cache(panel)
    for table in ["rates", "providers", "rate_providers", "held"]:
        d.read_parquet(src / (table + ".parquet")).create_view(table, replace=True)
    q(
        """create or replace temp table candidate as select distinct x.npi,x.county,x.ccn,x.postal,x.city,x.street,x.previous,
        r.organization,f.address,f.as_of,f.shard
        from read_parquet(?) x join read_parquet(?) f using(npi,postal)
        join read_parquet(?) r on x.npi=r.npi and x.postal=r.postal and x.city=r.city
        where x.state='TX' and r.state='TX' and r.kind='2' and regexp_matches(r.tax,'(^| )282N00000X( |$)')
          and f.panel=? and f.kind='FACILITY' and upper(trim(x.city))=f.city and r.county is not distinct from x.previous
          and f.as_of::date between date '2025-12-25' and date '2026-12-25'""",
        [
            str(cross / "matches.parquet"),
            str(directory),
            str(REG / "registry.parquet"),
            panel,
        ],
    )
    addresses = [
        r
        for r in q(
            "select distinct address,street from candidate where address is not null"
        ).fetchall()
        if same_street(*r)
    ]
    q("create or replace temp table verified(address varchar,street varchar)")
    if addresses:
        d.executemany("insert into verified values(?,?)", addresses)
    q(
        "create or replace temp table sites as from candidate semi join verified using(address,street)"
    )
    match_rates(d)
    q(
        """create temp table """
        + panel
        + """ as select distinct *,? as network,? as source_sha,
        date '2026-11-16' as snapshot from matched""",
        [network, sha],
    )
    print(
        panel,
        q(
            "select count(distinct ccn),count(distinct (ccn,code)),count(distinct county) from matched"
        ).fetchall(),
        flush=True,
    )


def run(verify, cross, score):
    meta = json.loads((cross / "evidence.json").read_bytes())
    require(
        meta["inputs"] == {p.name: h for p, h in INPUTS.items()}
        and meta["registry"] == hashfile(REG / "registry.parquet")
        and meta["sha256"] == hashfile(cross / "matches.parquet"),
        "Hospital evidence drift",
    )
    with duckdb.connect(
        config={"threads": 2, "memory_limit": "3GB", "max_temp_directory_size": "0GB"}
    ) as d:
        q = d.execute
        q("create temp table plans(plan_id varchar,county varchar,network varchar)")
        q("create temp table rules(code varchar,role varchar)")
        d.executemany("insert into rules values(?,?)", list(hospital_roles()))
        for panel in PANELS:
            review(d, panel, verify, cross)
        q("""create temp table screened as with raw as (from BAV union all from BFT),
         pool as (select code,role,median(cents) midpoint from (select distinct code,role,network,tin,county,cents from raw)
             group by code,role having count(distinct tin)>=3)
         select * exclude(midpoint) from raw join pool using(code,role)
         where cents between midpoint/5 and midpoint*3""")
        q(
            """create temp table evidence as select distinct 'TX' as state,p.plan_id,s.*,m.local_services,
           b.code is not null as prior from screened s join plans p using(county,network)
           join (from read_parquet(?) where state='TX' and candidate and evidence='network-name match') m using(county,plan_id,network)
           left join (from read_parquet(?) where state='TX') b on b.network=s.network and b.county=s.county and b.code=s.code""",
            [str(score / "measures.parquet"), str(score / "services.parquet")],
        )
        cur = q("""select network,count(distinct ccn) hospitals,count(distinct county) counties,count(distinct plan_id) plans,
           count(distinct (plan_id,county)) offerings,count(distinct (plan_id,county,code)) services,
           count(distinct (plan_id,county,code)) filter(not prior) first_service_price,
           count(distinct (plan_id,county)) filter(local_services=0) first_basket_service,
           count(distinct ccn) filter(previous is null) recovered_sites from evidence group by network""")
        results = [
            dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()
        ]
        print(results, flush=True)
        with reservation(50000000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="bcbstx-hospitals-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            print(out, flush=True)
            q(
                "copy (from evidence order by all) to ? (compression zstd)",
                [str(out / "evidence.parquet")],
            )
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "scope": "Product disclosure with issuer directory corroboration. Outpatient facility only. No POS supplied.",
                        "hospital_crosswalk": str(cross),
                        "directory_review": str(verify),
                        "score": score.name,
                        "results": results,
                        "sha256": hashfile(out / "evidence.parquet"),
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

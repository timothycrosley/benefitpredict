"""Private plan-specific outpatient facility evidence. No professional component."""

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_billing import READER
from scripts.marketplace_discovery import DEST
from scripts.marketplace_hospital_counties import INPUTS
from scripts.marketplace_multipart import DIRECTORIES as NH_DIRS
from scripts.marketplace_multipart import INDEX, PARTS
from scripts.marketplace_panels import DIRECTORIES, route_for
from scripts.national_address import street_keys
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def directories(state, info):
    expected = NH_DIRS if state == "NH" else DIRECTORIES[state]
    require(info["directories"] == expected, "Changed directory list")
    paths = []
    for key, digest in expected.items():
        p = ROOT / "raw/parity20" / ("provider-" + key)
        require(hashfile(p) == digest, "Directory drift")
        paths.append(str(p))
    return paths


def same_street(a, b):
    return bool(set(street_keys(a)) & set(street_keys(b)))


def extract(db, paths):
    db.execute(
        """create temp table candidates as select distinct addr.address as location,npi,ccn,county,city,postal,street,previous,
       p.plan_id,p.network_tier tier,filename,last_updated_on from (
       select npi,addresses,plans,parse_filename(filename) filename,last_updated_on from read_json(?,format='array',filename=true,
       columns={npi:'VARCHAR',type:'VARCHAR',last_updated_on:'DATE',
         addresses:'STRUCT(address VARCHAR,state VARCHAR,city VARCHAR,zip VARCHAR)[]',
         plans:'STRUCT(plan_id VARCHAR,plan_id_type VARCHAR,years INTEGER[],network_tier VARCHAR)[]'})
       semi join hospitals using(npi)
       where type='FACILITY' and last_updated_on between '2025-12-25' and '2026-12-25') d
       join hospitals h using(npi) cross join unnest(d.plans) t(p) cross join unnest(d.addresses) a(addr)
       where p.plan_id_type='HIOS-PLAN-ID' and list_contains(p.years,2027) and p.network_tier='PARTICIPATING'
       and addr.state=h.state
       and left(addr.zip,5)=h.postal and upper(trim(addr.city))=upper(trim(h.city))""",
        [paths],
    )

    pairs = [
        (x, y)
        for x, y in db.execute(
            "select distinct location,street from candidates where location is not null"
        ).fetchall()
        if same_street(x, y)
    ]
    db.execute("create temp table matches(location varchar,street varchar)")
    if pairs:
        db.executemany("insert into matches values(?,?)", pairs)
    db.execute(
        "create temp table facilities as select distinct * exclude(location) from candidates semi join matches using(location,street)"
    )


def rates(db):
    db.execute("""create temp table units as
      with eligible as (select rate_group_id from terms group by 1 having bool_and(coalesce(
        billing_class='institutional' and negotiated_type in ('negotiated','fee schedule')
        and negotiation_arrangement='ffs' and setting='outpatient' and service_codes='22' and modifiers=''
        and negotiated_rate>=0.20 and isfinite(negotiated_rate)
        and abs(negotiated_rate*100-round(negotiated_rate*100))<0.000001
        and regexp_full_match(expiration_date,'[0-9]{4}-[0-9]{2}-[0-9]{2}') and try_cast(expiration_date as date)>=date '2026-12-25'
        and regexp_full_match(billing_code,'[0-9]{5}') and upper(billing_code_type) in ('HCPCS','CPT','CPT/HCPCS'),false))
        and count(distinct (billing_code,negotiated_type,negotiated_rate))=1)
      select distinct t.rate_group_id,p.provider_group_id,npi, billing_code code,negotiated_type basis,
        round(negotiated_rate*100)::bigint cents,expiration_date,service_codes,modifiers,billing_class,setting,negotiation_arrangement
      from terms t semi join eligible using(rate_group_id) join refs using(rate_group_id)
      join people p using(provider_group_id) semi join hospitals using(npi)
      where p.tin_type='npi' and p.tin=p.npi
      qualify count(distinct cents) over(partition by npi,billing_code,negotiated_type)=1""")


def audit_state(job):
    st, ev, score, cross, out = job
    info = json.loads((ev / "evidence.json").read_bytes())
    require(
        info["index"] == INDEX and info["score"] == score.name,
        "Index or comparison changed",
    )
    route = info["routes"][1] if st == "NH" else info["route"]
    if st == "NH":
        require([r["digest"] for r in info["routes"]] == PARTS, "NH inputs")
    else:
        require(route == route_for(st), "Source drift")
    paths = directories(st, info)
    sha = route["digest"]
    tag = "billing" if st == "NH" else "panels"
    src = ROOT / "normalized/national-coverage" / tag / hashfile(READER) / sha
    audit = json.loads((src / "audit.json").read_bytes())
    require(audit["route"] == route and not audit["unresolved"], "Incomplete roster")
    for name, digest in audit["hashes"].items():
        require(hashfile(src / name) == digest, "Normalized source drift")
    with duckdb.connect(
        config={"threads": 2, "max_temp_directory_size": "0GB", "memory_limit": "4GB"}
    ) as db:
        q = db.execute
        for f, n in [
            ("rates", "terms"),
            ("rate_providers", "refs"),
            ("providers", "people"),
        ]:
            db.read_parquet(str(src / (f + ".parquet"))).create_view(n)
        q(
            "create temp table hospitals as from read_parquet(?) where state=?",
            [str(cross / "matches.parquet"), st],
        )
        extract(db, paths)
        rates(db)
        q(
            """create temp table linked as select distinct f.*,u.* exclude(npi),m.network,m.evidence,? as source_sha,
            date '2026-12-01' as snapshot,b.code is not null as in_basket,s.network is not null as prior,
            coalesce(s.negotiated,0)>0 as prior_negotiated
            from units u join facilities f using(npi)
            join (from read_parquet(?) where state=? and candidate and evidence='exact' and plan_id in (from unnest(?))) m
            using(county,plan_id)
            left join read_parquet(?) b on b.code=u.code
            left join (from read_parquet(?) where state=?) s on s.network=m.network and s.county=m.county and s.code=u.code
            qualify count(distinct u.cents) over(partition by f.plan_id,f.county,f.ccn,u.code,u.basis)=1""",
            [
                sha,
                str(score / "measures.parquet"),
                st,
                info["plans"],
                str(score / "basket.parquet"),
                str(score / "services.parquet"),
                st,
            ],
        )
        path = out / (st + ".parquet")
        q(
            "copy (from linked order by plan_id,county,code,basis,npi,provider_group_id,rate_group_id,filename) to ? (compression zstd)",
            [str(path)],
        )
        cur = q("""select basis,count(distinct ccn) hospitals,count(distinct plan_id) plans,count(distinct (plan_id,county)) offerings,
            count(distinct (plan_id,county,code)) services,
            count(distinct (plan_id,county,code)) filter(in_basket and not prior) first_price,
            count(distinct (plan_id,county,code)) filter(in_basket and not prior_negotiated and basis='negotiated') first_negotiated,
            count(distinct ccn) filter(previous is null) recovered_counties_sites
            from linked group by basis order by basis""")
        results = [
            dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()
        ]
        print(st, results, flush=True)
        return st, {
            "summary": results,
            "sha256": hashfile(path),
            "source": sha,
            "input": str(ev),
            "evidence": hashfile(ev / "evidence.json"),
        }


def run(cross, panels, nh, score):
    with reservation(2000000000):
        out = Path(tempfile.mkdtemp(prefix="outpatient-", dir=data_directory(DEST)))
        print(out, flush=True)
        audit = json.loads((cross / "evidence.json").read_bytes())
        require(
            audit["sha256"] == hashfile(cross / "matches.parquet")
            and audit["registry"] == hashfile(REG / "registry.parquet")
            and audit["inputs"] == {p.name: h for p, h in INPUTS.items()},
            "Crosswalk drift",
        )
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(
                pool.map(
                    audit_state,
                    [
                        (s, panels / s if s != "NH" else nh, score, cross, out)
                        for s in ("MO", "IN", "NH")
                    ],
                )
            )
        (out / "evidence.json").write_text(
            json.dumps(
                {
                    "states": results,
                    "score": score.name,
                    "crosswalk": str(cross),
                    "crosswalk_sha": audit["sha256"],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

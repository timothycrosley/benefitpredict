"""Trace the historical three-biller queue through retained exchange directory evidence."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_ambetter_ky_secondary import RAW, ZIP_SHA
from scripts.marketplace_practice_browser import DIGEST, FOLDER
from tests.benchmark_marketplace_bridge_peers import PIN, B, h, register

COUNTIES = {"TN-dac": "47179", "MS": "28051", "IA": "19065"}
GAP = h.OUT.parent / "discovery/centene-gaps-7nyodd77/sites.jsonl.gz"
GAP_SHA = "e7b8eaa145ee32bc68b19d6c0fd5dddd86c6c8388ba3390ee1aa5b590ef2f1c0"


def audit(db, key, county, history, info, panel, dest):
    q = db.execute
    state = key[:2]
    ref = panel["evidence"]
    ev = h.checked(Path(ref["folder"]) / "evidence.json", ref["sha256"])
    src = Path(ev["source"])
    meta = h.checked(src / "evidence.json", info["projection"])
    h.require(
        meta["inputs"]["digest"] == history["source"] == panel["source"] == src.name,
        "Mismatch",
    )
    register(
        db, FOLDER / (key + "-result.parquet"), history["files"]["result"], "history"
    )
    register(
        db, src / "providers.parquet", meta["hashes"]["providers.parquet"], "providers"
    )
    folder = Path(ev["directory"])
    directory = h.checked(folder / "evidence.json", ev["directory_hash"])
    h.require(
        (directory["type"], directory["year"], directory["tier"])
        == ("INDIVIDUAL", 2027, "PREFERRED"),
        "Directory scope",
    )
    for t in ["addresses", "memberships"]:
        register(db, folder / (t + ".parquet"), directory["files"][t + ".parquet"], t)
    q(
        """create temp table targets as select distinct plan_id,county,org,provider_id,provider,upper(trim(city)) city,
      provider_group_id,code,role,cents from history where county=? and identity_status='exact'
      and len(all_prices)=1 and unresolved=0
      qualify count(distinct org) over(partition by plan_id,county,code)>=3""",
        [county],
    )
    q("""create temp table members as select distinct provider_group_id,npi,'t'||replace(tin,'-','') as org
      from providers where tin_type='ein' and regexp_full_match(npi,'1[0-9]{9}')
      and provider_group_id in (select provider_group_id from targets)
      and 't'||replace(tin,'-','') in (select org from targets)""")
    q(
        """create temp table clinics as select distinct a.*,m.plan_id,counties,
         list_contains(counties,?) in_zip
         from addresses a join memberships m using(plan_set)
         left join geography using(postal)
         where a.state=? and m.plan_id in (select plan_id from targets)""",
        [county, state],
    )
    h.require(
        q(
            "select count(distinct plan_set),count(distinct plan_id)=(select count(distinct plan_id) from targets) from clinics"
        ).fetchone()
        == (1, True),
        "Heterogeneous plan set",
    )
    q("""create temp table screen as
      with people as (select distinct org,provider_group_id,npi from members),
      links as (select t.county,t.org,t.provider_group_id,t.city,p.npi,
        c.as_of is not null in_directory,c.city=t.city same_city,c.in_zip,len(c.counties)=1 single_zip,
        c.street<>'' street, c.accepting='accepting' accepting
        from (select distinct county,org,provider_group_id,city from targets) t left join people p using(org,provider_group_id)
        left join (from clinics where plan_id=(select min(plan_id) from clinics)) c using(npi)),
      counts as (select county,org,provider_group_id,city,
       count(distinct npi) members,
       count(distinct npi) filter(in_directory) listed,
       count(distinct npi) filter(in_directory and same_city) city_hits,
       count(distinct npi) filter(in_directory and in_zip) zip_hits,
       count(distinct npi) filter(in_directory and same_city and in_zip) city_zip_hits,
       count(distinct npi) filter(in_directory and same_city and street) roster,
       count(distinct npi) filter(in_directory and same_city and street and in_zip and single_zip and accepting) ready
      from links group by all) select distinct plan_id,code,c.* from targets join counts c using(county,org,provider_group_id,city)""")
    q(
        """create temp table orgcheck as select distinct t.org,t.city,t.plan_id,t.code,
           f.kind, f.npi is not null hit,t.city=upper(trim(f.city)) and list_contains(f.plans,t.plan_id) same_place
       from targets t left join facilities f on f.state=?
        and regexp_replace(upper(f.business),'[^A-Z0-9]','','g')=regexp_replace(upper(t.provider),'[^A-Z0-9]','','g')""",
        [state],
    )
    q("""create temp table measures as select plan_id,code,count(distinct org) billers,
       count(distinct org) filter (members>0) members,
       count(distinct org) filter (listed>0) listed,
       count(distinct org) filter (city_hits>0) same_city,
       count(distinct org) filter (zip_hits>0) zip_hits,
       count(distinct org) filter (city_zip_hits>0) city_zip_hits,
       count(distinct org) filter (roster>0) roster,
       count(distinct org) filter (ready>0) ready
       from screen group by all""")
    metrics = q(
        """select code,count(*),min(billers),min(members),min(listed),min(same_city),min(zip_hits),min(city_zip_hits),min(roster),min(ready) from measures group by all order by all"""
    ).fetchall()
    orgs = q(
        """select count(distinct org),count(distinct org) filter(hit),count(distinct org) filter(same_place) from orgcheck"""
    ).fetchone()
    coverage = q("""select count(distinct plan_id),count(distinct npi),count(distinct npi) filter(city in (select city from targets)),
      count(distinct npi) filter(in_zip) from clinics""").fetchone()
    geo = q("""select count(distinct npi),count(distinct npi) filter(street<>''),count(distinct npi) filter(accepting='accepting')
        from clinics where in_zip and city in (select city from targets)""").fetchone()
    path = dest / (key + ".parquet")
    q(
        "copy (from screen order by all) to ? (format parquet,compression zstd)",
        [str(path)],
    )
    return {
        "panel": key,
        "county": county,
        "by_code": metrics,
        "organizations": orgs,
        "coverage": coverage,
        "geography": geo,
        "sha": h.hashfile(path),
        "projection": info["projection"],
        "directory": ev["directory_hash"],
    }


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with h.reservation(4_000_000):
        hist = h.checked(FOLDER / "report.json", DIGEST)["panels"]
        panels = h.checked(h.BASE / "summary.json", h.PIN)
        bridges = h.checked(B / "review.json", PIN)["panels"]
        h.require(
            h.hashfile(GAP) == GAP_SHA and h.hashfile(RAW / "zipcounty") == ZIP_SHA,
            "Changed geography",
        )
        out = Path(
            tempfile.mkdtemp(prefix="practice-top-", dir=h.data_directory(h.OUT))
        )
        print(out, flush=True)
        reports = {}
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "260MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db:
            db.execute(
                """create table geography as select GEOID_ZCTA5_20 postal,list(distinct GEOID_COUNTY_20) counties from read_csv(?,all_varchar=true,delim='|') group by all""",
                [str(RAW / "zipcounty")],
            )
            db.execute(
                """create table facilities as select * from read_json(?,format='newline_delimited',columns={state:'VARCHAR',city:'VARCHAR',npi:'VARCHAR',business:'VARCHAR',kind:'VARCHAR',plans:'VARCHAR[]'})""",
                [str(GAP)],
            )
            for k, c in COUNTIES.items():
                db.execute("begin")
                reports[k] = audit(db, k, c, hist[k], bridges[k], panels[k], out)
                print(
                    k,
                    reports[k]["by_code"],
                    reports[k]["organizations"],
                    reports[k]["coverage"],
                    reports[k]["geography"],
                    flush=True,
                )
                db.execute("rollback")
        p = out / "review.json"
        p.write_text(
            json.dumps(
                {
                    "reports": reports,
                    "history": DIGEST,
                    "facilities": GAP_SHA,
                    "zip": ZIP_SHA,
                    "credit": 0,
                    "columns": [
                        "code",
                        "keys",
                        "min distinct billers",
                        "min with members",
                        "min directory",
                        "min city",
                        "min ZCTA",
                        "min city and ZCTA",
                        "min city and street",
                        "min city street unique ZCTA accepting",
                    ],
                    "limits": "City and ZIP checks are leads only. Cached organizations cover a subset of selected gap ZIPs. No service or location attribution.",
                },
                indent=2,
            )
        )
        print(h.hashfile(p))


if __name__ == "__main__":
    main()

"""Corroborate Oscar institutional prices without inferring clinician or patient prices."""

import json
import sys
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_bcbstx_hospitals import hospital_roles, match_rates
from scripts.marketplace_hospital_counties import INPUTS
from scripts.marketplace_oscar_tx import DIRECTORIES, PLAN_HASH, RAW
from scripts.marketplace_oscar_tx_expand import NETWORKS, route
from scripts.marketplace_oscar_tx_rates import INDEX, PANELS
from scripts.marketplace_outpatient import same_street
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def sites(path, state, hospitals, plans):
    with path.open("rb") as f:
        for item in ijson.items(f, "item"):
            key = item["npi"]
            if key not in hospitals or item["type"] != "FACILITY":
                continue
            city, postal, street, county = hospitals[key]
            day = item["last_updated_on"]
            if not "2025-12-25" <= day <= "2026-12-25":
                continue
            addresses = {
                a["address"]
                for a in item["addresses"]
                if a["state"] == state
                and a["zip"][:5] == postal
                and a["city"].strip().upper() == city.strip().upper()
                and same_street(a["address"], street)
            }
            for p in item["plans"]:
                if (
                    p["plan_id_type"] == "HIOS-PLAN-ID"
                    and 2027 in p["years"]
                    and p["network_tier"] == "PREFERRED"
                    and (p["plan_id"], county) in plans
                ):
                    for address in addresses:
                        yield key, p["plan_id"], address, day


def review(d, cross, proof, expirations):
    info = json.loads(proof.read_bytes())
    tag = proof.name.split("-")[0]
    if tag in PANELS:
        state = "TX"
        product, network, _, sha = PANELS[tag]
        allowed = [product]
        directory = DIRECTORIES[tag]
    else:
        state = tag[:2]
        _, _, network, products, sha, *directory = NETWORKS[tag]
        allowed = sorted(set(products) - set(route(tag)[1]))
        if not allowed:
            return
    require(
        info.get("group", "accepted") == "accepted"
        and info["index"] == INDEX
        and list(directory) == info["directory"]
        and info["plan_file"] == PLAN_HASH
        and info["network"] == network
        and info["sha256"] == sha,
        "Wrong report",
    )
    catalog = proof.with_name(tag + "-catalog.parquet")
    require(hashfile(catalog) == info["files"][catalog.name], "Changed plans")
    q = d.execute
    plans = set(
        q(
            "select distinct plan_id,county from read_parquet(?) where network=? and left(plan_id,10) in (from unnest(?))",
            [str(catalog), network, allowed],
        ).fetchall()
    )
    require(plans, "Missing plan mapping")
    source = Path(info["source"])
    core = json.loads((source / "evidence.json").read_bytes())
    require(core["inputs"]["digest"] == sha, "Disclosure drift")
    for name in ("providers", "rates", "rate_providers"):
        file = source / (name + ".parquet")
        require(hashfile(file) == core["hashes"][file.name], "Reader drift")
        d.read_parquet(file).create_view(name, replace=True)
    q(
        """create or replace temp table eligible as select distinct c.*,r.organization from read_parquet(?) c
       join read_parquet(?) r using(npi,city,postal,state) semi join providers using(npi)
       where c.state=? and r.kind='2' and regexp_matches(r.tax,'(^| )282N00000X( |$)')
       and r.county is not distinct from c.previous qualify count(*) over(partition by npi)=1""",
        [str(cross / "matches.parquet"), str(REG / "registry.parquet"), state],
    )
    hospitals = {
        n: (city, postal, street, county)
        for n, city, postal, street, county in q(
            "select npi,city,postal,street,county from eligible"
        ).fetchall()
    }
    path = RAW / directory[0]
    counts = q("""select expiration_date,count(*) from rates where billing_class='institutional' and setting='outpatient'
        group by all order by 1""").fetchall()
    expirations[tag] = counts
    rows = []
    if hospitals and any(day and day >= "2027-01-01" for day, _ in counts):
        require(hashfile(path) == directory[2], "Changed directory")
        rows = sorted(set(sites(path, state, hospitals, plans)))
    q(
        "create or replace temp table participation(npi varchar,plan_id varchar,address varchar,as_of date)"
    )
    if rows:
        d.executemany("insert into participation values (?,?,?,?)", rows)
    q(
        "create or replace temp table sites as from eligible join participation using(npi)"
    )
    match_rates(d)
    q(
        """create or replace temp table result as select *,? as network,? as source_sha,? as shard,date '2026-12-01' as snapshot
       from matched""",
        [network, sha, path.name],
    )
    q("create temp table if not exists combined as from result limit 0")
    q("insert into combined from result")
    print(
        tag,
        len(hospitals),
        len(rows),
        q(
            "select count(distinct ccn),count(distinct (plan_id,county,code)) from result"
        ).fetchone(),
        flush=True,
    )


def run(cross, score, *folders):
    meta = json.loads((cross / "evidence.json").read_bytes())
    require(
        meta["inputs"] == {p.name: h for p, h in INPUTS.items()}
        and meta["registry"] == hashfile(REG / "registry.parquet")
        and meta["sha256"] == hashfile(cross / "matches.parquet"),
        "Hospital evidence drift",
    )
    proofs = [f for folder in folders for f in sorted(folder.glob("*-evidence.json"))]
    require(proofs and len({p.name for p in proofs}) == len(proofs), "Duplicate panels")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1600MB",
            "max_temp_directory_size": "0GB",
        }
    ) as d:
        q = d.execute
        q("create temp table held(rate_group_id bigint)")
        q("create temp table rules(code varchar,role varchar)")
        d.executemany("insert into rules values(?,?)", list(hospital_roles()))
        expirations = {}
        for proof in proofs:
            review(d, cross, proof, expirations)
        q("""create temp table screened as with pool as
            (select state,code,role,median(cents) midpoint from (select distinct state,code,role,network,replace(tin,'-','') as tax,county,cents from combined)
               group by all having count(distinct tax)>=3)
            select * exclude(midpoint) from combined join pool using(state,code,role) where cents between midpoint/5 and midpoint*3""")
        q(
            """create temp table evidence as select distinct s.*,m.local_services,b.code is not null as prior from screened s
            join (from read_parquet(?) where candidate and evidence='network-name match') m using(state,county,plan_id,network)
            left join read_parquet(?) b on b.state=s.state and b.network=s.network and b.county=s.county and b.code=s.code""",
            [str(score / "measures.parquet"), str(score / "services.parquet")],
        )
        results = q("""select state,count(distinct ccn),count(distinct plan_id),count(distinct (plan_id,county)),
           count(distinct(plan_id,county,code)),count(distinct(plan_id,county,code)) filter(not prior),
           count(distinct(plan_id,county)) filter(local_services=0) from evidence group by 1 order by 1""").fetchall()
        print(results, flush=True)
        with reservation(70_000_000):
            out = Path(
                tempfile.mkdtemp(
                    prefix="oscar-hospitals-",
                    dir=data_directory(ROOT / "reports/national-discovery"),
                )
            )
            dest = out / "evidence.parquet"
            q("copy (from evidence order by all) to ? (compression zstd)", [str(dest)])
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "scope": "Private product-level institutional outpatient, POS unspecified",
                        "score": str(score),
                        "crosswalk": str(cross),
                        "proofs": {str(p): hashfile(p) for p in proofs},
                        "columns": [
                            "state",
                            "hospitals",
                            "plans",
                            "offerings",
                            "units",
                            "new_units",
                            "new_offerings",
                        ],
                        "results": results,
                        "expiration_dates": expirations,
                        "sha256": hashfile(dest),
                    },
                    indent=2,
                )
            )
            print(out, flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

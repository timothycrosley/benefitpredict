"""Measure directory corroboration without asserting clinician-level service availability."""

import argparse
import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_combine import remap
from scripts.marketplace_product import EVIDENCE, REVIEWS
from scripts.national_batch import OUT
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DIRECTORIES = {
    "TX": (
        "0eb765e8fdc27351",
        "45e969055f2f58eddca6eadba5e2cd313cbda6f7008d070b8fb1796a3e1b3632",
    ),
    "FL": (
        "7d0d14d9c288adcc",
        "047ebc6ffbfacde4452410ee3afcc9c0e3bf021635eede86eed41acea04a63d3",
    ),
}


def check(db, state, source, identity, out):
    q = db.execute
    name, sha = DIRECTORIES[state]
    path = ROOT / "raw/parity20" / ("clinicians-" + name)
    require(hashfile(path) == sha, "Directory changed")
    digest = REVIEWS[state].digest
    keys = identity / f"{state}-extra.parquet"
    require(
        hashfile(keys) == json.loads(keys.with_suffix(".json").read_bytes())["map"],
        "Mapping drift",
    )
    receipt = json.loads((source / "snapshot.json").read_bytes())
    for t in ("providers", "plans", "prices"):
        p = source / (t + ".parquet")
        require(hashfile(p) == receipt["sha256"][p.name], "Candidate drift")
        db.read_parquet(str(p)).create_view(t)
    q(
        """create temp table offered as select county,plan_id,network from plans
         where evidence=? and year=2027""",
        [EVIDENCE],
    )
    q(
        """create temp table priced as select distinct county,provider_id,network
         from prices where sources=[?] and network in (select network from offered)""",
        [digest],
    )
    # Use the same private billing keys and held-record policy as the merge.
    # A matching label on its own cannot establish organization identity.
    for label in ("base", "extra"):
        file = identity / f"{state}-{label}.parquet"
        require(
            hashfile(file) == json.loads(file.with_suffix(".json").read_bytes())["map"],
            "Mapping drift",
        )
        q(f"create temp table {label} as from read_parquet(?)", [str(file)])
    require(remap(db) == receipt["counts"]["held_providers"], "Quarantine drift")
    q("""create temp table groups_local as
         select p.county,p.provider_id,p.network,e.org from priced p
         join providers using(county,provider_id)
         join mapping m using(county,provider_id,provider,city)
         join extra e on e.county=m.county and e.provider_id=m.old_id
         where starts_with(e.org,'t')""")
    q(
        """create temp table roster as
         select distinct county,provider_id,network,npi,postal
         from (select distinct npi,'t'||regexp_replace(tin,'[^0-9]','','g') as org
           from read_parquet(?)) p join read_parquet(?) r using(npi)
         join groups_local using(county,org)
         where r.kind='1' and r.state=? and regexp_full_match(postal,'[0-9]{5}')""",
        [str(OUT / digest / "providers.parquet"), str(REG / "registry.parquet"), state],
    )
    q(
        """create temp table records as select npi,last_updated_on,addresses,plans
         from read_json(?,format='array',columns={npi:'VARCHAR',type:'VARCHAR',
           last_updated_on:'DATE',addresses:'STRUCT(state VARCHAR,zip VARCHAR)[]',
           plans:'STRUCT(plan_id VARCHAR,plan_id_type VARCHAR,years INTEGER[],network_tier VARCHAR)[]'})
         semi join roster using(npi) where type='INDIVIDUAL'
         and last_updated_on between '2025-12-24' and '2026-12-24'""",
        [str(path)],
    )
    q(
        """create temp table matched as
         select distinct county,network,provider_id,npi,postal,plan_id,
             last_updated_on,plan.network_tier as tier
         from records d join roster r using(npi)
         join offered o using(county,network)
         cross join unnest(d.plans) u(plan)
         where plan.plan_id=o.plan_id and plan.plan_id_type='HIOS-PLAN-ID'
         and list_contains(plan.years,2027) and exists
         (select 1 from unnest(d.addresses) a(addr) where addr.state=? and left(addr.zip,5)=postal)""",
        [state],
    )
    q(
        """copy (select county,network,plan_id,provider_id,count(distinct npi) as clinicians,
              list(distinct tier order by tier) as tiers,min(last_updated_on) as earliest,
              max(last_updated_on) as latest
         from matched group by all order by county,plan_id,provider_id)
         to ? (format parquet,compression zstd)""",
        [str(out / (state + ".parquet"))],
    )
    q(
        """copy (select county,network,plan_id,code,role,modifier,basis,
             count(distinct provider_id) as corroborated_groups
         from prices join (select distinct county,network,plan_id,provider_id from matched)
         using(county,network,provider_id) where sources=[?] group by all
         order by county,network,plan_id,code,role,modifier,basis)
         to ? (format parquet,compression zstd)""",
        [digest, str(out / (state + "-codes.parquet"))],
    )
    summary = q("""select (select count(*) from priced),(select count(*) from groups_local),
          count(distinct (county,provider_id)),count(distinct npi),count(distinct (county,plan_id)),
          count(distinct plan_id) from matched""").fetchone()
    print(state, summary, flush=True)
    return {
        "priced_groups": summary[0],
        "groups_with_billing_key": summary[1],
        "matched_groups": summary[2],
        "clinicians": summary[3],
        "offerings": summary[4],
        "plans": summary[5],
        "source": f"https://providermrf.uhc.com/api/stream/ui/ifp/providers/JSON_Providers_{state}IEX.json",
        "sha256": sha,
        "code_table": hashfile(out / (state + "-codes.parquet")),
        "disclosure": digest,
        "table": hashfile(out / (state + ".parquet")),
    }


def run(candidate, identity):
    with reservation(2_000_000_000) as root:
        out = data_directory(
            tempfile.mkdtemp(prefix="directory-", dir=data_directory(root / "reports"))
        )
        print(out, flush=True)
        summary = {}
        for state in DIRECTORIES:
            with duckdb.connect(
                config={
                    "threads": 4,
                    "memory_limit": "8GB",
                    "max_temp_directory_size": "0GB",
                }
            ) as db:
                summary[state] = check(db, state, candidate / state, identity, out)
        (out / "report.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("identity", type=Path)
    run(**vars(parser.parse_args()))

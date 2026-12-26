"""Test published directory participation independently for each recovered fee unit."""

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_basket import basket
from scripts.marketplace_billing import READER, wellpoint
from scripts.marketplace_billing_bundle import prepare
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DIRECTORIES = {
    "TX": [
        (
            "369b4869411405f9",
            "b5bbb73a4f7bf2647d4deb4fd6140095ceb2c2097961c1784efaea6451be55fd",
        ),
        (
            "a202f0a7b25ce09a",
            "d66d8f0d518aa5f292a451993661527c954cabd4ea233a3c2911747574a97f9b",
        ),
    ],
    "FL": [
        (
            "c90ac1427c1f2d26",
            "759ebaa450305a8f0765e7e95ec46ecfb99141e873129e74b97b53e69e0aac78",
        )
    ],
}


def match(db, paths):
    db.execute(
        """create temp table listing as
        select distinct file,npi,plan.plan_id,postal,last_updated_on,plan.network_tier tier
        from (select parse_filename(filename) as file,npi,last_updated_on,plans,addresses
          from read_json(?,format='array',filename=true,columns={npi:'VARCHAR',type:'VARCHAR',
            last_updated_on:'DATE',addresses:'STRUCT(state VARCHAR,city VARCHAR,zip VARCHAR)[]',
            plans:'STRUCT(plan_id VARCHAR,plan_id_type VARCHAR,years INTEGER[],network_tier VARCHAR)[]'})
          semi join members using(npi)
          where type='INDIVIDUAL' and last_updated_on between date '2025-12-25' and date '2026-12-25') d
        join registry r using(npi) cross join unnest(d.plans) t(plan)
        where plan.plan_id_type='HIOS-PLAN-ID' and list_contains(plan.years,2027)
         and plan.network_tier='PARTICIPATING' and r.kind='1'
         and exists(select 1 from unnest(d.addresses) a(addr)
         where addr.state=r.state and left(addr.zip,5)=r.postal and upper(trim(addr.city))=upper(trim(r.city)))""",
        [paths],
    )


def support(db, route):
    q = db.execute
    q("""create temp table corroborated as
    select distinct d.file,d.plan_id,d.npi,d.last_updated_on,d.tier,b.provider_id,m.tin billing_npi,
        m.county,m.provider_group_id,'n'||m.practice org,c.network
    from listing d join members m using(npi)
    join (select county,provider_id,unnest(billing_npis) tin from billing) b using(county,tin)
    join catalog c on c.county=m.county and c.plan_id=d.plan_id and c.year=2027
    where d.postal=m.billing_zip and c.evidence='exact'""")
    # Require the actual NPI in the exact group qualifying for this role.
    # An organization's weighted median can be an unobserved amount.
    q(
        """create temp table supported as
        select distinct c.*,a.code,a.role,a.modifier,a.cents[1] cents,a.basis,a.snapshot,
            a.sources[1] source_sha from corroborated c
        join qualified k using(county,provider_group_id,npi,org)
        join links l using(provider_group_id)
        join acceptable r using(rate_group_id,role)
        join additions a on c.network=a.network and c.county=a.county and c.provider_id=a.provider_id
         and r.code=a.code and r.basis=a.basis and r.modifier=a.modifier
         and if(r.role='speech','speech-care',r.role)=a.role and round(r.amount*100)=a.cents[1]
        join terms t using(rate_group_id)
        where a.basis='fee schedule' and t.modifiers='' and a.modifier=''
          and r.score=0 and t.negotiated_rate=r.amount
          and c.plan_id in (from unnest(?)) and a.sources=[?]""",
        [route["plans"], route["digest"]],
    )


def check(params):
    candidate, out, state = params
    paths = []
    for key, sha in DIRECTORIES[state]:
        path = ROOT / "raw/parity20" / ("provider-" + key)
        require(hashfile(path) == sha, "Directory drift")
        paths.append(str(path))
    folder = candidate / "private" / state
    receipt = json.loads((folder / "evidence.json").read_bytes())
    route = wellpoint(state)
    require(receipt["route"] == route, "Route mismatch")
    for filename, sha in receipt["files"].items():
        require(hashfile(folder / filename) == sha, "Supplement changed")
    output = out / (state + ".parquet")
    with (
        tempfile.TemporaryDirectory(dir=out) as tmp,
        duckdb.connect(
            config={
                "threads": 3,
                "memory_limit": "8GB",
                "temp_directory": tmp,
                "max_temp_directory_size": "5GB",
            }
        ) as db,
    ):
        q = db.execute
        plan = candidate / state / "plans.parquet"
        require(
            hashfile(plan)
            == json.loads((plan.parent / "snapshot.json").read_bytes())["sha256"][
                "plans.parquet"
            ],
            "Plan mismatch",
        )
        db.read_parquet(str(plan)).create_view("catalog")
        db.read_parquet(str(folder / "added.parquet")).create_view("additions")
        db.read_parquet(str(folder / "roster.parquet")).create_view("billing")
        q("create temp table routes as select distinct county,network from additions")
        source = (
            ROOT
            / "normalized/national-coverage/billing"
            / hashfile(READER)
            / route["digest"]
        )
        for name, sha in json.loads((source / "audit.json").read_bytes())[
            "hashes"
        ].items():
            require(hashfile(source / name) == sha, "Normalized source changed")
        prepare(db, state, source, Path(tmp))
        match(db, paths)
        support(db, route)
        q(
            "copy (from supported order by county,plan_id,provider_id,code,npi,billing_npi,provider_group_id,file) to ? (compression zstd)",
            [str(output)],
        )
        results = q(
            """select count(distinct plan_id),count(distinct (county,plan_id)),count(distinct npi),
          count(distinct (county,provider_id)),count(distinct (county,plan_id,code)) filter(code in (from unnest(?))),
          count(distinct (county,plan_id)) filter(code='99213'),min(last_updated_on)::varchar,max(last_updated_on)::varchar
          from supported""",
            [[r[0] for r in basket()]],
        ).fetchall()[0]
        print(state, results, flush=True)
        return state, {
            "counts": results,
            "sha256": hashfile(output),
            "directories": DIRECTORIES[state],
        }


def run(candidate):
    with reservation(20_000_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="billing-directory-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        print(out, flush=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            audit = dict(pool.map(check, [(candidate, out, s) for s in DIRECTORIES]))
        (out / "evidence.json").write_text(
            json.dumps({"candidate": candidate.name, "states": audit}, indent=2)
        )


if __name__ == "__main__":
    run(Path(sys.argv[1]))

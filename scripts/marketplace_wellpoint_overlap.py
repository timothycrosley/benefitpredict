"""Independent historical Wellpoint overlap exclusions. Never modifies the input."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_roster import wa
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PINS = {
    "TX": (
        "dfc1e78d4cb56147cc89fa7effea80d5ef865128cc9bf489f11515c2f7429d7d",
        "39ba881ff212a259f95f5028fc04b88e14081eebecf3090a3223bb7c76988709",
        "65032d44eac4cfc108a1cc1138bb5bd5ecd4a1965094a45fcdc77c6fd2c510bc",
        "2b7ab55b4f3796e33a3891e2326e2b75a578c8a7849d9e19cfd77baca58e8e91",
        "682ccf0a87ec1441f4c18bd59842963d4cd2b1bb284e6f0126e38c0c578790e0",
    ),
    "FL": (
        "c10053f2bc23d6ae79ed1a85ac057ce26cd74c42ebf6faad74eca403ab5e40a3",
        "a3217a3c76285bbf4d473d25c56063b73bd03b63403d0de5aea83541e46cecc3",
        "06702f6567e408081e4d2f222d3429ce7cf14256d1a02b84e71d4f22f77f421b",
        "11c0d05008d2054b4ac09705155c87d0648725c5d99e303d2ec25d856fc81213",
        "fb9b7acdfb224ec1b76efc8ee8b662f1e7bd93bc44573cd1663f0bc09df5b7c6",
    ),
}


def prepare(state):
    digest, *pins = PINS[state]
    (folder,) = (ROOT / "normalized/national-coverage/billing").glob("*/" + digest)
    support = (
        ROOT / f"reports/national-discovery/billing-directory-lcqaf3uw/{state}.parquet"
    )
    base = (
        ROOT
        / f"staging/national-coverage/participation-2wwlxkg4/{state}/participation.parquet"
    )
    people = (
        ROOT / f"staging/national-coverage/billing-9m63lff2/{state}/providers.parquet"
    )
    audit = folder / "audit.json"
    require(
        [hashfile(p) for p in (base, support, people, audit)] == pins, "Input drift"
    )
    meta = json.loads(audit.read_bytes())
    require(
        meta["route"]["digest"] == digest
        and all(hashfile(folder / k) == v for k, v in meta["hashes"].items()),
        "Normalized evidence drift",
    )
    db = duckdb.connect(
        config={"threads": 1, "memory_limit": "420MB", "max_temp_directory_size": "0GB"}
    )
    for path, k in [(support, "support"), (base, "base"), (people, "people")] + [
        (folder / f"{k}.parquet", k) for k in ["rates", "providers", "rate_providers"]
    ]:
        db.read_parquet(str(path)).create_view(k)

    check(db, digest)
    return db


def check(db, digest):
    q = db.execute
    q("create temp table allowed(code varchar,role varchar,places varchar[])")
    db.executemany(
        "insert into allowed values(?,?,?)",
        [
            (code, role, list(pos))
            for code, role in q("select distinct code,role from support").fetchall()
            for r, m, pos in wa.rules("CPT" if code.isdigit() else "HCPCS", code)
            if not m and ("speech-care" if r == "speech" else r) == role
        ],
    )
    q(
        """create table needed as select distinct county,provider_id,npi,billing_npi,provider_group_id,code,role,cents,places from support left join allowed using(code,role)"""
    )
    q(
        """create table linked as select distinct npi,tin as billing_npi,provider_group_id from providers semi join needed on providers.npi=needed.npi and providers.tin=needed.billing_npi where tin_type='npi'"""
    )
    q("""create table schedule as select provider_group_id,rate_group_id,billing_code code,round(negotiated_rate*100)::bigint cents,service_codes,setting,billing_code_type
 from rates join rate_providers using(rate_group_id) where billing_class='professional' and setting in ('outpatient','both') and negotiated_type='fee schedule' and modifiers='' and negotiation_arrangement='ffs' and expiration_date='9999-12-31' and negotiated_rate>0""")
    q("""create table matching as select distinct n.*,l.provider_group_id other_group,t.rate_group_id,t.cents other_cents,t.service_codes,t.setting,t.billing_code_type,
  list_intersect(n.places,string_split(t.service_codes,',')) overlap_pos from needed n join linked l using(npi,billing_npi) join schedule t on t.provider_group_id=l.provider_group_id and t.code=n.code where list_has_any(n.places,string_split(t.service_codes,','))""")

    require(
        q("select count(*) from needed where places is null").fetchone()[0] == 0,
        "Missing POS",
    )
    q(
        """create temp table anchors as select * from matching where provider_group_id=other_group and cents=other_cents"""
    )
    require(
        q(
            """select count(*) from needed anti join anchors using(npi,billing_npi,county,provider_id,code,role,cents,provider_group_id)"""
        ).fetchone()[0]
        == 0,
        "Unanchored directory amount",
    )
    q("""create temp table conflict as select distinct a.* exclude(other_cents,other_group),b.other_group,b.other_cents,b.rate_group_id alternative_rate_group,b.setting alternative_setting,b.service_codes alternative_pos
 from anchors a join matching b using(npi,billing_npi,county,provider_id,code,role,cents,provider_group_id,billing_code_type)
 where a.cents<>b.other_cents and list_has_any(a.overlap_pos,b.overlap_pos)""")
    q("""create table flagged as select distinct s.county,s.plan_id,s.network,s.code,p.provider,p.city,s.role,s.cents
 from support s join conflict using(npi,billing_npi,county,provider_id,code,role,cents,provider_group_id)
 join people p using(county,provider_id) """)
    q(
        """create table actual as select b.*,f.cents is not null disputed, count(distinct b.cents) over(partition by county,plan_id,network,code,provider,city,role)>1 collapsed
 from base b left join flagged f using(county,plan_id,network,code,provider,city,role,cents)
 where b.source_sha =?""",
        [digest],
    )

    q(
        "create view rejected as select * exclude(disputed,collapsed) from actual where disputed or collapsed"
    )


def export(state):
    db = prepare(state)
    q = db.execute
    info = {
        "state": state,
        "pins": PINS[state],
        "counts": q(
            "select disputed,collapsed,count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from actual group by all order by 1,2"
        ).fetchall(),
        "lost_units": q(
            "select count(*) from (select plan_id,county,code from actual group by all having bool_and(disputed or collapsed))"
        ).fetchone()[0],
    }
    with reservation(20_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix=f"wellpoint-{state}-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        for name in ("conflict", "rejected"):
            p = out / (name + ".parquet")
            q(
                f"copy (select * from {name} order by all) to ? (format parquet,compression zstd)",
                [str(p)],
            )
            info[name] = hashfile(p)
        (out / "audit.json").write_text(json.dumps(info, indent=2))
        print(out, info)
    db.close()


if __name__ == "__main__":
    for st in PINS:
        export(st)

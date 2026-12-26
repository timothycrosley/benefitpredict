"""Lower bounds for comparable professional TX HCSC product links.
Only mapped EINs with unambiguous displayed identities count. The projection
excludes institutional components, including those for the same service.
No independent ownership, complete service, or current-price claim is made.
"""

import json
from collections import Counter
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_overlap as audit
from scripts.national_release import hashfile
from scripts.national_verify import require

IDENTITY = audit.ROOT / "compact/national-coverage/identity-32k4lt4n/TX-base.parquet"
PARENT = "2e4c972864e8f2f12d73e9bdaa63b34635049873b968f3828a683e01ac1ae0d8"
REPORTS = {
    "BFT": (
        "bcbstx-conflict-BFT-8icrp7fg",
        "b0fd853744bb10d60e0cb746b684dd6c8042549af8428dd11fff9b46b065e9f0",
    ),
    "BAV": (
        "bcbstx-conflict-BAV-e50ckpsm",
        "01d108ba8d88dc16a401626dcce81b0b940ef164a21c6544752c6d32a57f1618",
    ),
}
KEY = (
    "county,provider,city,role,code,cents,service_codes,directory_date,expiration_date"
)


def comparable(db):
    # One panel, one source, only unmodified professional outpatient negotiated FFS.
    q = db.execute
    q(
        "create temp table rules(code varchar,role varchar,service_codes varchar,places varchar[])"
    )
    db.executemany(
        "insert into rules values (?,?,?,?)",
        [
            (c, r, ss, audit.role_pos(c, r, ss))
            for c, r, ss in q(
                "select distinct code,role,service_codes from kept"
            ).fetchall()
        ],
    )
    require(
        not q("from rules where len(places)=0 limit 1").fetchall(),
        "Unexpected place of service",
    )
    q("""create temp table counts as with comparable as (
   select distinct county,provider,city,code,role,cents,org,unnest(places) pos
   from kept join rules using(code,role,service_codes)
 ), clean as (
   from comparable window w as (partition by county,provider,city,role,code,pos)
   qualify count(distinct cents) over(partition by county,code,role,pos,org)=1
    and count(distinct org) over w=1 and count(distinct cents) over w=1
 ), by_scope as (
   select county,code,role,pos,count(distinct org) billers from clean
    where regexp_full_match(org,'t[0-9]{9}') and org<>'t000000000' and cents>0 group by all
 )
 select county,code,max(billers) billers from by_scope group by all""")


def panel(db, tag):
    network, digest = audit.PANELS[tag][-2:]
    folder, sha = REPORTS[tag]
    report = audit.META.parent / folder
    p = audit.META / f"{tag}-evidence.json"
    require(
        hashfile(report / "manifest.json") == sha
        and hashfile(p) == audit.PANELS_SHA[tag],
        "Panel receipt changed",
    )
    m = json.loads((report / "manifest.json").read_bytes())
    e = json.loads(p.read_bytes())
    require(
        m["network"] == e["network"] == network
        and m["source_sha"] == digest
        and m["input_hash"] == audit.PIN
        and m["panel_hash"] == audit.PANELS_SHA[tag],
        "Incorrect network",
    )
    for name, path, pin in [
        ("idmap", IDENTITY, e["identity"]),
        ("rejected", report / "rejected.parquet", m["files"]["rejected.parquet"]),
        *[
            (t, audit.META / f"{tag}-{t}.parquet", e["files"][f"{tag}-{t}.parquet"])
            for t in ("supported", "catalog")
        ],
    ]:
        require(hashfile(path) == pin, "Evidence drift")
        db.read_parquet(str(path)).create_view(name)
    q = db.execute
    q(f"""create temp table kept as with claims as (
    select s.*,s.as_of::date directory_date,s.expires expiration_date,i.provider,i.city,i.org
    from supported s join idmap i using(county,provider_id)
    where regexp_full_match(s.npi::varchar,'1[0-9]{{9}}')
 )
 from claims anti join rejected using({KEY})""")
    q(f"create temp table displayed as select distinct {KEY} from kept")
    # Full reconstruction at county scope must explain every corrected professional link.
    require(
        not q(
            f"""from (from screen where network=? and source_sha=? and billing_class='professional') s
 anti join displayed using({KEY}) limit 1""",
            [network, digest],
        ).fetchall(),
        "Unexpected display",
    )
    q("""create temp table expected as
 select plan_id,county,code,count(*) n from displayed join catalog using(county) group by all""")
    q(
        """create temp table revised as
 select plan_id,county,code,count(*) links,count(*) filter(billing_class='professional' and setting='outpatient'
   and modifier='' and expiration_date>=date '2027-01-01' and directory_date=date '2026-12-07') prof
 from screen where network=? and source_sha=? and state='TX' and year=2027 and disclosure_level='product'
 and basis='negotiated' and snapshot=date '2026-11-16' group by all""",
        [network, digest],
    )
    stats = m["measures"]["revised"]
    require(
        q("select count(*),sum(links) from revised").fetchall()
        == [(stats["services"], stats["price_links"])]
        and not q(
            """from expected full join revised using(plan_id,county,code) where coalesce(n,0)<>coalesce(prof,0) limit 1"""
        ).fetchall(),
        "Corrected parent mismatch",
    )
    comparable(db)
    return q("""select plan_id,county,code,links,coalesce(billers,0) from revised left join counts using(county,code)
 order by 1,2,3""").fetchall()


def replay(path):
    require(hashfile(path) == PARENT, "TX screened parent changed")
    results = {}
    for tag in REPORTS:
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1220MB",
                "temp_directory": "",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as db:
            db.read_parquet(str(path)).create_view("screen")
            results[tag] = panel(db, tag)
    return results


def credit(db, results):
    updates = []
    for tag, rows in results.items():
        network, sha = audit.PANELS[tag][-2:]
        cur = db.execute(
            """select p.plan,p.county,p.code,p.price_links from product_unit p
    join rate_overlap_hold h on p.state=h.state and p.plan=h.plan_id and p.county=h.county and p.network=h.network
    where p.state='TX' and p.network=? and p.sha=? and p.basis='negotiated'
    order by 1,2,3""",
            (network, sha),
        )
        floors = Counter()
        services = Counter()
        for plan, county, code, n, billers in rows:
            require(
                cur.fetchone() == (plan, county, code, n) and 0 <= billers <= n,
                "TX product evidence drift",
            )
            services[plan, county] += 1
            if billers >= 3:
                floors[plan, county] += 1
        require(cur.fetchone() is None, "Extra TX product evidence")
        seen = set()
        for plan, county, n, old, qold in db.execute(
            """select c.plan,c.county,c.current_services,c.three_negotiated_floor,q.choices
    from current_basket c join listing_quality q using(state,county,plan)
    where c.state='TX' and c.network=?""",
            (network,),
        ):
            key = plan, county
            require(
                old == qold
                and old in (0, floors[key])
                and floors[key] <= services[key] <= n
                and key not in seen,
                "TX floor mismatch",
            )
            seen.add(key)
        require(services.keys() <= seen, "TX missing listing")
        updates.extend((v, p, c) for (p, c), v in floors.items())
    require(len({(p, c) for v, p, c in updates}) == len(updates), "TX duplicate credit")
    with db:
        for table, col in [
            ("current_basket", "three_negotiated_floor"),
            ("listing_quality", "choices"),
        ]:
            result = db.executemany(
                f"update {table} set {col}=? where state='TX' and plan=? and county=?",
                updates,
            )
            require(result.rowcount == len(updates), "TX missing update")
    return {
        "units": sum(v for v, p, c in updates),
        "listings": len(updates),
        "ownership_verified": False,
    }


def apply(db):
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='rate_overlap_hold'"
    ).fetchone():
        return {}
    (source,) = db.execute(
        "select version from imported where name='participation'"
    ).fetchone()
    return credit(db, replay(Path(source) / "TX/participation.parquet"))

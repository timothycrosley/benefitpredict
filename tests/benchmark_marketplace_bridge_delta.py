"""Exact listing-service differences for historical Centene billers. No coverage credit."""

import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from tests.benchmark_marketplace_bridge_identity import BRIDGE, PIN, h, verify
from tests.benchmark_marketplace_lost_services import read
from tests.benchmark_marketplace_production import EXPORT, MANIFEST, REPORTS, SCORES

MAPS = {
    "centene-bridge-identity-4op2mbuu": "d75573ab71956f1680c0bf4070d3d64a29f634eee28db737c299987359e14887",
    "centene-bridge-remaining-_ctsxz2_": "833562730911f87679506554614c7de8f4a23c2a94f7f70fa1eec192908f693a",
}
HISTORY = h.OUT / "alternative-county-4_gsuih5"
PRIOR = "23c99b31af4330d6c074a0ad3568d0f1dd3c854a131abd1743558900fe52cf68"
OFFICE = h.OUT / "office-history-v57jsvyv/evidence.csv"
OFFICE_SHA = "5a371e6dcf07c80cb19a03ab782f5c3f751c8ec1d0290f8c416009e696439f0e"
CHECKPOINT = EXPORT.parent / "review-2x9q203f"
STAMP = "1a504bbf247ab9435cde5ccd92eb43a83eba43d012404f33170778c334a8772c"


def inputs(d):
    src = h.checked(BRIDGE / "review.json", PIN)
    files = {}
    for folder, sha in MAPS.items():
        m = h.checked(h.OUT / folder / "review.json", sha)
        h.require(m["bridge"] == PIN, "Source drift")
        for k, v in m["panels"].items():
            if "sha" not in v:
                continue
            h.require(
                k not in files and src["panels"][k]["source"] == v["source"],
                "Panel drift",
            )
            files[k] = verify(h.OUT / folder / (k + ".parquet"), v["sha"])
    h.require(
        set(files) == {k for k, v in src["panels"].items() if "sha" in v},
        "Missing panel",
    )
    d.read_parquet(list(files.values()), filename=True).create_view("raw")
    q = d.execute
    h.require(
        q(
            "select count(*),countif(identity_status is distinct from 'exact') from raw"
        ).fetchall()
        == [(132682, 0)],
        "Identity drift",
    )
    q("""create table keys as select parse_filename(filename,true) panel,left(panel,2) state,plan_id,county,network,code,in_alt,
     count(*) bridge_rows,count(distinct org) billers,count(distinct cents) amount_count,count(distinct role) roles
     from raw group by all""")
    h.require(
        q(
            "select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) from keys"
        ).fetchall()
        == [(35497, 35497, 2203)],
        "Key drift",
    )
    d.read_parquet(
        verify(
            HISTORY / "services.parquet",
            h.checked(HISTORY / "summary.json", PRIOR)["sha256"],
        )
    ).create_view("history")
    d.read_csv(verify(OFFICE, OFFICE_SHA), all_varchar=True).create_view("office")
    q("""create table queue as select state,plan as plan_id,county,code,'queue' kind from history
     union all select left(panel,2),plan,county,code,'office' from office""")
    h.require(
        q("select count(*),count(distinct(plan_id,county,code)) from queue").fetchall()
        == [(65271, 65271)],
        "Queue drift",
    )
    h.require(
        not q(
            "from office anti join keys on office.plan=keys.plan_id and office.county=keys.county and office.code=keys.code limit 1"
        ).fetchall(),
        "Office drift",
    )


def checkpoints(d):
    name, sha = list(SCORES.items())[-1]
    p = REPORTS / name
    files = h.checked(p / "report.json", sha)["files"]
    ex = h.checked(EXPORT / "manifest.json", MANIFEST)
    h.require(
        ex["service_index"]["baseline"] == files["services.parquet"], "Candidate drift"
    )
    for t in ("measures", "basket", "services", "before_services"):
        d.read_parquet(verify(p / (t + ".parquet"), files[t + ".parquet"])).create_view(
            t
        )
    q = d.execute
    h.require(
        q("select count(*),count(distinct code) from basket").fetchall()
        == [(256, 256)],
        "Basket drift",
    )
    states = [s for (s,) in q("select distinct state from keys").fetchall()]
    for f, t, hashes in [
        ("coverage", "catalog", ex["coverage"]),
        ("services", "candidate", ex["service_index"]["markets"]),
    ]:
        d.read_parquet(
            [verify(EXPORT / s / (f + ".parquet"), hashes[s]) for s in states]
        ).create_view(t)
    q("""create table pairs as select k.*,area,zip_status,priced_services,rucc,local_services
        from (select distinct state,county,plan_id,network from keys) k join catalog using(state,county,plan_id)
        join (from measures where not candidate) using(state,county,plan_id,network)""")
    h.require(
        q("select count(*),count(distinct(plan_id,county)) from pairs").fetchall()
        == [(2203, 2203)],
        "Noncanonical listing",
    )
    q("""create table old as select state,county,network,code,scoped,negotiated from (
        from services where state not in (select distinct state from before_services) union all from before_services)
        semi join pairs using(state,county,network)""")
    q("""create table now as select state,county,plan_id,network,code,direct_match,inferred_product,inferred_admission,
        undated_baseline is not null as historical from candidate semi join pairs using(state,county,plan_id)""")
    h.require(
        not q("""select 1 from pairs left join (select state,county,network,count(*) n from old group by all)
         using(state,county,network) left join (select state,county,plan_id,network,count(*) m from now group by all)
         using(state,county,plan_id,network)
         where local_services<>coalesce(n,0) or priced_services<>coalesce(m,0) limit 1""").fetchall(),
        "Snapshot service drift",
    )
    verify(CHECKPOINT / "parent.json", STAMP)
    file = CHECKPOINT / "inventory.sqlite"
    wal = file.with_suffix(".sqlite-wal")
    h.require(not wal.exists() or not wal.stat().st_size, "Uncheckpointed database")
    support = []
    with closing(
        sqlite3.connect(file.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("pragma cache_size=-5000")
        db.execute("pragma temp_store=memory")

        def lookup(query, key):
            h.require(
                all(
                    "SCAN " not in r[-1]
                    for r in db.execute("explain query plan " + query, key)
                ),
                "Unindexed",
            )
            return db.execute(query, key).fetchall()

        for st, co, pid, net, n in q(
            "select state,county,plan_id,network,priced_services from pairs order by all"
        ).fetchall():
            key = st, co, pid
            v = lookup(
                "select network,canonical_plan,current_services,services from current_basket where state=? and county=? and plan=?",
                key,
            )
            h.require(len(v) == 1 and v[0][:3] == (net, pid, n), "Market drift")
            support.append((key, v))
            for table in (
                "alternative_review",
                "observation_review",
                "admission_alternatives",
            ):
                vals = lookup(
                    "select distinct code from "
                    + table
                    + " where state=? and county=? and plan=? order by code",
                    key,
                )
                support.append((key, table, vals))
    overlay = [
        (*key, t, c)
        for key, t, vals in (r for r in support if len(r) == 3)
        for (c,) in vals
    ]
    q(
        "create table overlay(state varchar,county varchar,plan_id varchar,kind varchar,code varchar)"
    )
    if overlay:
        q(
            "insert into overlay select unnest(?),unnest(?),unnest(?),unnest(?),unnest(?)",
            list(zip(*overlay)),
        )
    return hashlib.sha256(json.dumps(support).encode()).hexdigest()


def run(d):
    inputs(d)
    digest = checkpoints(d)
    q = d.execute
    q("""create table delta as select k.*,area,rucc,zip_status,category,priced_services,local_services,
        old.code is not null production,old.scoped,old.negotiated,
        now.code is not null candidate,coalesce(now.historical,false) historical,
        coalesce(now.direct_match,false) direct,coalesce(now.inferred_product,false) product,
        queue.kind queue_type,qp.plan_id is not null queued_pair,extra.kinds overlays,
        queue.kind is null and now.code is null and extra.kinds is null incremental
        from keys k join pairs using(state,county,plan_id,network)
        left join basket using(code)
        left join old using(state,county,network,code)
        left join now using(state,county,plan_id,network,code)
        left join queue using(state,county,plan_id,code)
        left join (select distinct state,county,plan_id from queue) qp using(state,county,plan_id)
        left join (select state,county,plan_id,code,string_agg(kind,',' order by kind) kinds from overlay group by all) extra
        using(state,county,plan_id,code)""")
    h.require(
        q("select count(*),count(distinct(plan_id,county,code)) from delta").fetchall()
        == [(35497, 35497)],
        "Join drift",
    )

    def stats(by):
        return read(
            d,
            f"""select {by},count(*) as services,count(distinct(plan_id,county)) as listings,
            count(distinct plan_id) as plans,count(distinct county) as counties,
            countif(category is not null) basket_keys,countif(production) production_keys,
            countif(candidate) candidate_keys,countif(historical) historical_keys,
            countif(queue_type='queue') queue_keys,countif(queue_type='office') office_keys,
            countif(overlays is not null) overlay_keys,countif(incremental) incremental_keys,
            count(distinct(plan_id,county)) filter(where incremental) opportunities,
            count(distinct(plan_id,county)) filter(where incremental and not queued_pair and priced_services=0) empty_new_pairs,
            countif(incremental and billers>=3) three_biller_keys,
            countif(incremental and code='99213') office_99213
            from delta group by all order by all""",
        )

    out = Path(
        tempfile.mkdtemp(prefix="centene-bridge-delta-", dir=h.data_directory(h.OUT))
    )
    dest = out / "delta.parquet"
    q(
        "copy (from delta order by all) to ? (format parquet,compression zstd)",
        [str(dest)],
    )
    report = {
        "sha": h.hashfile(dest),
        "maps": MAPS,
        "bridge": PIN,
        "history": PRIOR,
        "office": OFFICE_SHA,
        "production": list(SCORES.items())[-1],
        "export": MANIFEST,
        "stamp": STAMP,
        "lookup": digest,
        "total": stats("'all' as population"),
        "market": stats("state,panel"),
        "regional": stats("area"),
        "categories": stats("category"),
        "overlap": stats(
            "queue_type,production,candidate,historical,incremental,in_alt"
        ),
        "service": stats("code"),
        "limits": "Historical opportunities. Distinct billing identifiers only. Basket membership does not establish benefit eligibility, site, contract or current price.",
        "credit": 0,
    }
    path = out / "review.json"
    path.write_text(json.dumps(report, indent=2))
    print(out, h.hashfile(path), report["total"], report["regional"])


if __name__ == "__main__":
    with (
        h.reservation(25_000_000),
        h.duckdb.connect(
            config={
                **h.CONFIG,
                "threads": 1,
                "memory_limit": "295MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        run(d)

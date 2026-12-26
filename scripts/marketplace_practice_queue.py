"""Reconcile private historical practice witnesses with the listing loss ledger."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_admission_originals import LOSS, PINS
from scripts.marketplace_practice_browser import (
    DIGEST,
    FOLDER,
    OUT,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)

PARENT = OUT / "alternative-county-4_gsuih5"
DELTA = OUT / "centene-bridge-delta-9y_8q4mi"
OLD = "23c99b31af4330d6c074a0ad3568d0f1dd3c854a131abd1743558900fe52cf68"
NEW = "96275e81acdebbcf99588465a838c82696f5eaf5d7c61710b1846b7c5c9062ac"


def prep(d):
    old = checked(PARENT / "summary.json", OLD)
    delta = checked(DELTA / "review.json", NEW)
    practice = checked(FOLDER / "report.json", DIGEST)
    for name, p, pin in [
        ("prior", PARENT / "services.parquet", old["sha256"]),
        ("delta", DELTA / "delta.parquet", delta["sha"]),
    ]:
        require(hashfile(p) == pin, "Changed " + name)
        d.read_parquet(str(p)).create_view(name)
    paths = []
    for panel, data in practice["panels"].items():
        f = FOLDER / (panel + "-result.parquet")
        require(hashfile(f) == data["files"]["result"], "Changed practice evidence")
        paths.append(str(f))
    d.read_parquet(paths, filename=True).create_view("evidence")
    require(hashfile(LOSS) == PINS[0], "Changed loss population")
    d.read_csv(str(LOSS), all_varchar=True).create_view("ledger")
    d.execute(
        """create table loss as select state,plan plan_id,county,reason from ledger where reason!='new_reviewed'"""
    )


def build(d):
    q = d.execute
    q("""create table support as
 select replace(parse_filename(filename,true),'-result','') panel,plan_id,county,network,code,
 count(distinct org) billers,
 count(distinct org) filter(len(all_prices)=1 and unresolved=0) clear_billers,
 count(distinct role) roles, bool_or(len(panel_prices)>1) competing,
 bool_and(len(group_prices)=1 and group_prices[1]=cents and identity_status='exact') verified_amount
 from evidence group by all""")
    require(
        q("""select count(*),countif(coalesce(s.verified_amount,false) and s.billers=x.billers and s.roles=x.roles and x.production)
 from delta x full join support s using(panel,plan_id,county,network,code)""").fetchone()
        == (35497, 35497),
        "Incomplete practice support",
    )
    q("""create table combined as
 select panel,state,plan plan_id,county,code,'prior review' evidence,null::int billers,null::int clear_billers,null::boolean competing
 from prior union all
 select x.panel,x.state,x.plan_id,x.county,x.code,'historical practice',s.billers,s.clear_billers,s.competing
 from delta x join support s using(panel,plan_id,county,network,code)""")
    require(
        q(
            "select count(*),count(distinct(plan_id,county,code)) from combined"
        ).fetchone()
        == (100569, 100569),
        "Duplicate service",
    )
    q("""create table review as select c.*,l.reason,false current_credit
 from combined c left join loss l using(state,plan_id,county)""")
    require(
        q(
            """select count(*),countif(evidence='historical practice' and reason is distinct from 'centene') from review"""
        ).fetchone()
        == (100569, 0),
        "Unexpected listing",
    )

    q("""create table backlog as select state,plan_id,county,reason,count(code) review_keys,
 countif(coalesce(evidence='historical practice',false)) practice_keys,countif(coalesce(clear_billers>=1,false)) one_clear,
 countif(coalesce(clear_billers>=3,false)) three_clear,countif(coalesce(billers>=3,false)) three_observed
 from loss left join review using(state,plan_id,county,reason) group by all""")
    require(q("select count(*) from backlog").fetchone() == (13220,), "Loss drift")

    def rows(sql):
        cur = q(sql)
        return [
            dict(zip([c[0] for c in cur.description], r, strict=True))
            for r in cur.fetchall()
        ]

    return {
        "losses": rows("""select reason,count(*) listings,countif(review_keys>0) historical_targets,
 countif(practice_keys>0) practice_targets,countif(one_clear>0) any_uncontested_biller,
 countif(three_clear>0) three_uncontested_billers from backlog group by all order by listings desc"""),
        "practice": rows("""select case when clear_billers=0 then 'none' when clear_billers=billers then 'all' else 'some' end unopposed_billers,
 count(*) as service_keys,countif(coalesce(clear_billers>=3,false)) three_clear from review where billers is not null group by all order by all"""),
        "priority": rows("""select state,left(plan_id,5) issuer,county,count(*) listings,sum(three_clear) robust_keys,sum(one_clear) leads
 from backlog where one_clear>0 group by all order by robust_keys desc,leads desc,state,county,issuer"""),
    }


def run():
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "400MB", "max_temp_directory_size": "0B"}
    ) as d:
        prep(d)
        stats = build(d)
        print(stats["losses"], stats["practice"], stats["priority"][:3])

        with reservation(20000000):
            out = Path(
                tempfile.mkdtemp(prefix="practice-queue-", dir=data_directory(OUT))
            )
            stats.update(
                practice_report=DIGEST, prior=OLD, delta=NEW, verified_current_gain=0
            )
            for table in ("review", "backlog"):
                p = out / (table + ".parquet")
                d.execute(
                    "copy (from "
                    + table
                    + " order by all) to ? (format parquet,compression zstd)",
                    [str(p)],
                )
                stats[table] = hashfile(p)
            (out / "report.json").write_text(json.dumps(stats, indent=2))
            print(out, hashfile(out / "report.json"))


if __name__ == "__main__":
    run()

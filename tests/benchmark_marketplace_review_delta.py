"""Count incremental scope without double-crediting alternatives or unsupported holds."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from scripts.marketplace_benchmark_check import check, snapshot
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BASE = ROOT / "staging/national-coverage"


def compare(db):
    db.execute("pragma temp_store=memory")
    db.execute("""create temp table delta(state,county,plan,network,code,reason,change,
      primary key(state,county,plan,code)) without rowid""")
    db.execute("""insert into delta select state,county,plan,network,code,'role hold',-1
      from tx_taxonomy_hold where remaining_links=0""")
    db.execute("""insert into delta select distinct state,county,plan,network,code,'Oscar title',1
      from az018_review""")
    db.execute("""insert into delta
       select state,county,plan,network,code,'place split',1 from (
          select state,county,plan,network,code from observation_review
          except select state,county,plan,network,code from reviewed_product_unit)""")
    require(
        db.execute(
            """select count(*),sum(patient_estimate) from admission_alternatives"""
        ).fetchone()
        == (120, 0)
        and not db.execute(
            """select 1 from admission_alternatives a join current_basket b using(state,plan,county,network) where b.current_services>0 limit 1"""
        ).fetchone()
        and not db.execute(
            "select 1 from admission_alternatives join delta using(state,county,plan,network) limit 1"
        ).fetchone(),
        "Conditional terms credited",
    )
    counts = dict(db.execute("select reason,count(*) from delta group by reason"))
    require(
        counts == {"role hold": 2745, "Oscar title": 109, "place split": 376},
        "Incremental evidence drift",
    )
    db.execute("""create temp table adjusted as
      with diffs as (select state,county,plan,network,sum(change) net from delta group by 1,2,3,4)
      select b.*,coalesce(net,0) delta,current_services+min(coalesce(net,0),0) screened,
        current_services+coalesce(net,0) exploratory
      from current_basket b left join diffs using(state,county,plan,network)""")

    require(
        db.execute("""select sum(delta),sum(abs(delta)),min(screened-direct),min(denominator-exploratory)
        from adjusted""").fetchone()[:2]
        == (-2260, 3230),
        "Overlap or missing key",
    )
    require(
        not db.execute(
            "select 1 from adjusted where screened<direct or exploratory>denominator limit 1"
        ).fetchone(),
        "Invalid bounds",
    )
    require(
        not db.execute("""with survivor as (
        select county,plan,network,count(distinct code) n from reviewed_product_unit where state='TX' group by 1,2,3)
        select 1 from adjusted a left join survivor s using(county,plan,network) where a.delta<0
        and (current_services<>inferred_product or coalesce(s.n,0)<>a.screened) limit 1""").fetchone(),
        "TX alternate source",
    )
    result = {
        "deltas": counts,
        "private": True,
        "admission_alternatives_counted": False,
        "limits": "Exploratory adds historical product links only. No site guarantees or patient cost. Three-biller floors require rematching.",
    }
    for col in ("current_services", "screened", "exploratory"):
        cur = db.execute(f"""select count(*) listings,sum({col}>0) priced,
           count(distinct case when {col}>0 then canonical_plan end) plans_priced,
           sum({col}) services,sum({col}*5>=denominator*4) at_least_80pct,
           sum(direct) direct_units,sum(direct_negotiated) negotiated_direct
           from adjusted""")
        result[col] = dict(
            zip([x[0] for x in cur.description], cur.fetchone(), strict=True)
        )
    result["affected"] = list(
        db.execute("""select state,area,count(*),sum(current_services),sum(screened),sum(exploratory)
           from adjusted where delta<>0 group by state,area order by 1,2""")
    )
    return result


def run(name):
    folder = BASE / name
    require(folder.parent == BASE and name.startswith("review-"), "Wrong path")
    with reservation(40000000):
        parity = check(BASE / "review-6yco9g3u", folder, "identical", True)
        require(parity["ok"], "Parent drift")
        uri, stat = snapshot(folder)
        with closing(sqlite3.connect(uri, uri=True)) as db:
            result = compare(db)
        require(snapshot(folder)[1] == stat, "Changed during audit")
        result["checkpoint"] = name
        result["progress_sha"] = hashfile(folder / "progress.json")
        out = Path(
            tempfile.mkdtemp(
                prefix="screened-pricing-",
                dir=data_directory(ROOT / "reports/national-coordination/integration"),
            )
        )
        print(out, result)
        (out / "review.json").write_text(json.dumps(result, indent=2))
        (out / "parity.json").write_text(json.dumps(parity, indent=2))


if __name__ == "__main__":
    import sys

    run(sys.argv[1])

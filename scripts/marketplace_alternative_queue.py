"""Private, auditable queues only. Never modify current coverage or direct prices."""

import duckdb

from scripts.marketplace_pos_overlay import checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

BASE = ROOT / "reports/national-coordination/integration"
COVERAGE = BASE / "alternative-coverage-xy40clgh"
PIN = "1f0a245270903cc345cc200b7120b85a6b27ab552dcaf82a0bf60bd6094bd1d8"
INDEX = BASE / "alternative-index-t8e_m_1h"


def bind(db):
    report = checked(COVERAGE / "summary.json", PIN)
    index = checked(INDEX / "report.json", report["index"])
    for k, source in index.items():
        require(
            hashfile(INDEX / (k + ".parquet")) == source["sha"],
            "Historical evidence drift",
        )
    path = COVERAGE / "services.parquet"
    require(hashfile(path) == report["services"], "Alternative queue changed")
    db.execute("""create table alternative_review(state text, plan text, county text, network text, code text,
      multiple integer, identity_hold integer, narrow_option integer, covered_at_checkpoint integer,
      primary key(state,plan,county,network,code)) without rowid""")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "160MB", "max_temp_directory_size": "0GB"}
    ) as d:
        cur = d.execute(
            """select state,plan_id,county,network,code,multi,uncertain_identity,narrow,covered
           from read_parquet(?)""",
            [str(path)],
        )
        while batch := cur.fetchmany(4096):
            db.executemany(
                "insert into alternative_review values(?,?,?,?,?,?,?,?,?)", batch
            )
    require(
        not db.execute("""select 1 from alternative_review a where not exists
       (select 1 from current_basket b where b.state=a.state and b.county=a.county and b.plan=a.plan and b.network=a.network) limit 1""").fetchone(),
        "Unmatched alternative",
    )
    return {
        "summary": PIN,
        "index": report["index"],
        "path": str(INDEX),
        "comparison_checkpoint": report["checkpoint"],
        "counts_at_checkpoint": report["counts"],
        "columns": report["columns"],
        "scope": report["scope"],
        "verified_gains": 0,
    }

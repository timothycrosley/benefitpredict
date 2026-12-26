"""Private, additional observed prices. Never add them to direct service coverage."""

from pathlib import Path

import duckdb

from scripts.marketplace_pos_overlay import PARENT, checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

EVIDENCE = ROOT / "reports/national-coordination/integration/price-recovery-f04mgfc9"
PIN = "014dc0601d7d756acf7bafdc3a988d19981b5219db3307d734224c3c41db4602"


def review(db):
    db.execute("drop table if exists observation_review")
    row = db.execute(
        "select version from imported where name='participation'"
    ).fetchone()
    if not row or hashfile(Path(row[0]) / "manifest.json") != PARENT:
        return None
    proof = checked(EVIDENCE / "report.json", PIN)
    require(proof["private"] and proof["parent"] == PARENT, "Wrong baseline")
    for name, digest in proof["proof"].items():
        require(hashfile(EVIDENCE / name) == digest, "Observation drift")
    db.execute("""create table observation_review(state text,plan text,county text,network text,code text,pos text,
     source_sha text,links integer,primary key(state,plan,county,network,code,pos,source_sha)) without rowid""")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "250MB", "max_temp_directory_size": "0GB"}
    ) as d:
        rows = d.execute(
            """select state,plan_id,county,network,code,service_codes,source_sha,count(*)
             from read_parquet(?) where not patient_estimate and disclosure_level='product'
             and plan_scope='product inference' and service_site='unverified' and time_scope='historical disclosure'
             group by all""",
            [str(EVIDENCE / "recovered.parquet")],
        ).fetchall()
    db.executemany("insert into observation_review values(?,?,?,?,?,?,?,?)", rows)
    require(
        not db.execute("""select 1 from observation_review r where not exists
      (select 1 from current_basket b where b.state=r.state and b.county=r.county and b.plan=r.plan and b.network=r.network) limit 1""").fetchone(),
        "Unmatched panel",
    )
    links, units, listings = (
        db.execute("""select sum(links),count(distinct plan||county||code),
      count(distinct plan||county) from observation_review""").fetchone()
    )
    require((links, units, listings) == (2056, 975, 764), "Scope mismatch")
    return {
        k: proof[k]
        for k in (
            "links",
            "link_units",
            "listings",
            "distinct_scopes",
            "raw_counts",
            "incremental_service_keys",
            "scope",
            "verified_gains",
        )
    } | {"sha": PIN}

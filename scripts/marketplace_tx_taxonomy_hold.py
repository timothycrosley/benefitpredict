"""Private diagnostic only. Never mutate service, provider or coverage metrics."""

import json
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_choices as bc
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

AUDIT = ROOT / "reports/national-coordination/integration/tx-denominator-xurk6rxg"
PIN = "63dbf2478708f2268a115603442b3fc2f29e4805567fe7da651788759ffb6cff"


def _panel(conn, tag, report):
    network, sha = bc.audit.PANELS[tag][-2:]
    path = AUDIT / f"{tag}-deltas.parquet"
    require(hashfile(path) == report["pins"]["deltas"], "TX taxonomy evidence changed")
    conn.read_parquet(str(path)).create_view("flags", replace=True)
    q = conn.execute
    require(
        q(f"select count(*)=count(distinct ({bc.KEY})) from flags").fetchall()
        == [(True,)],
        "Duplicate TX taxonomy flag",
    )
    q(
        f"""create or replace temp table units as
       select plan_id as plan,county,code,count(*) price_links,
         countif(billing_class='professional') professional_links,
         countif(coalesce(flag,false) and billing_class='professional') lost_links,
         min(snapshot)::varchar snapshot,min(directory_date)::varchar directory_date
       from screen left join (select *,true flag from flags) using({bc.KEY})
       where state='TX' and year=2027 and network=? and source_sha=? and disclosure_level='product'
         and basis='negotiated'
       group by all""",
        [network, sha],
    )
    row = q("""with pairs as (
         select plan,county,sum(lost_links) links,countif(lost_links>0) affected,
          countif(lost_links=price_links) lost,countif(price_links>lost_links) kept
         from units group by all)
       select sum(links),sum(affected),sum(lost),countif(affected>0),countif(lost>0),countif(kept=0)
       from pairs""").fetchall()[0]
    require(list(row) == report["all_holds"], "TX taxonomy totals changed")
    expected = {}
    holds = []
    for plan, county, code, total, professional, lost, snapshot, directory in q(
        "from units"
    ).fetchall():
        expected[(network, plan, county, code)] = (sha, total, snapshot, directory)
        if lost:
            holds.append(
                (
                    "TX",
                    plan,
                    county,
                    code,
                    network,
                    sha,
                    tag,
                    total,
                    professional,
                    lost,
                    total - lost,
                    professional - lost,
                )
            )
    return expected, holds


def _verify(db, expected):
    # Compare every key in the two panels, including services with no hold.
    networks = tuple(bc.audit.PANELS[t][-2] for t in bc.REPORTS)
    for network, plan, county, code, basis, sha, n, snapshot, directory in db.execute(
        """select network,plan,county,code,basis,sha,price_links,snapshot,directory_date
           from product_unit where state='TX' and network in (?,?)""",
        networks,
    ):
        require(
            basis == "negotiated"
            and expected.pop((network, plan, county, code), None)
            == (sha, n, snapshot, directory),
            "Unexpected TX product unit",
        )
    require(not expected, "Missing TX product unit")


def _store(db, rows):
    db.execute("drop table if exists main.tx_taxonomy_hold")
    db.execute("""create table main.tx_taxonomy_hold(
        state text not null check(state='TX'),plan text,county text,code text,network text,sha text,
        panel text not null,price_links integer not null,professional_links integer not null,
        lost_links integer not null,remaining_links integer not null,remaining_professional_links integer not null,
        primary key(plan,county,code,network,sha),
        check(lost_links>0 and lost_links<=professional_links and professional_links<=price_links
          and remaining_links=price_links-lost_links and remaining_professional_links=professional_links-lost_links)
        ) without rowid""")
    db.executemany(
        "insert into main.tx_taxonomy_hold values(?,?,?,?,?,?,?,?,?,?,?,?)", rows
    )


def review(db):
    """Replay onto an isolated review inventory. No credit for hypothetical rematches."""
    db.execute("savepoint tx_taxonomy")
    try:
        path = AUDIT / "audit.json"
        require(hashfile(path) == PIN, "TX taxonomy audit changed")
        audit = json.loads(path.read_bytes())
        versions = list(
            db.execute("select version from imported where name='participation'")
        )
        require(len(versions) == 1, "Missing TX participation version")
        parent = Path(versions[0][0]) / "TX/participation.parquet"
        require(hashfile(parent) == bc.PARENT, "TX participation changed")
        expected = {}
        rows = []
        panels = {}
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "175MB",
                "max_temp_directory_size": "0GB",
            }
        ) as conn:
            conn.read_parquet(str(parent)).create_view("screen")
            for tag in bc.REPORTS:
                panel_expected, holds = _panel(conn, tag, audit[tag])
                expected.update(panel_expected)
                rows.extend(holds)
                panels[tag] = dict(
                    zip(audit["counts"], audit[tag]["all_holds"], strict=True)
                )
                del panel_expected
        _verify(db, expected)
        _store(db, rows)
        summary = {
            name: sum(p[name] for p in panels.values()) for name in audit["counts"]
        }
        summary.update(
            {
                "audit": PIN,
                "participation": bc.PARENT,
                "panels": panels,
                "metrics_changed": False,
            }
        )
    except BaseException:
        db.execute("rollback to tx_taxonomy")
        db.execute("release tx_taxonomy")
        raise
    db.execute("release tx_taxonomy")
    return summary

import sqlite3
from decimal import Decimal

import duckdb
import pytest

from scripts.marketplace_ct_benchmark import apply, bands
from scripts.wa_storage import ROOT

FOLDER = ROOT / "staging/national-coverage/ct2027-jrjao4gp"


def test_rounded_ranges():
    plans = {
        k: {"metal": m, "base": Decimal(100), "area_factors": {"1": Decimal(1)}}
        for k, m in enumerate(("Expanded Bronze", "Gold", "Silver"))
    }
    official = {"Gold": [144, 144], "Silver": [144, 144], "Bronze": [143, 144]}
    assert bands(plans, "1", official)["Bronze"] == [143, 144, 1, 0]


@pytest.mark.skipif(not FOLDER.exists(), reason="Private CT inputs unavailable")
def test_comparison_preserves_partial_rates():
    db = sqlite3.connect(":memory:")
    db.executescript("""
 create table imported(name primary key,version);
 create table issuer_rate(plan,county,age,monthly_cents,detail);
 create table official_supply(state,plan,county,premium_ready);
 """)
    apply(db, None)
    db.execute("insert into imported values('market_ct',?)", (str(FOLDER),))
    with duckdb.connect(config={"threads": 1}) as d:
        db.executemany(
            "insert into issuer_rate values(?,?,?,?,?)",
            d.execute(
                "select plan_id,county,age,monthly_cents,to_json(r) from read_parquet(?) r",
                [str(FOLDER / "benchmark.parquet")],
            ).fetchall(),
        )
        db.executemany(
            "insert into official_supply values(?,?,?,?)",
            d.execute(
                "select state,plan_id,county,premium_ready from read_parquet(?)",
                [str(FOLDER / "plans.parquet")],
            ).fetchall(),
        )
    db.commit()
    prior = db.execute("select * from issuer_rate").fetchall()
    for folder in (FOLDER, None):
        apply(db, folder)
        assert db.execute(
            "select modeled_minus_reported_cents,count(*) from ct_benchmark_comparison group by 1 order by 1"
        ).fetchall() == [(0, 6), (1, 2)]
        assert db.execute("select * from issuer_rate").fetchall() == prior
        assert db.execute(
            "select sum(premium_ready) from official_supply"
        ).fetchone() == (0,)
    db.execute("update issuer_rate set monthly_cents=monthly_cents+1")
    with pytest.raises(ValueError, match="altered exchange amount"):
        apply(db, None)

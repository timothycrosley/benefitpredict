import sqlite3

import duckdb
import pytest

from scripts.marketplace_blue_designs import BLUE, PRIOR
from scripts.marketplace_blue_designs import apply as corroborate
from scripts.marketplace_blue_routes import ROOT, apply, merge, network_files

SCORE = ROOT / "reports/basket-5nklk3w3"
AREA = ROOT / "reports/national-coordination/discovery/rbis-areas-v1-d03wgqdy"


def ledger():
    db = sqlite3.connect(":memory:")
    db.executescript("""
 create table imported(name primary key,version);
 create table official_supply(state,plan,county,name,submission,choices);
 create table offering(state,plan,county,name,issuer,network,basis,services,negotiated);
 create table catalog(state,plan,year,network,basis);
 create table source(url,sha,primary key(url,sha));
 create table contribution(metric,unit,team,proof,primary key(metric,unit,team,proof));
 create table preliminary_plan(state,plan,network,service_area);
 create table preliminary_area(state,plan,county,partial,zips);
 """)
    return db


def test_no_national_or_generic_route():
    plans = [
        {
            "plan_id_type": "hios",
            "plan_id": "57129MN009",
            "plan_name": "Blue Plus Metro MN",
            "plan_market_type": "individual",
        }
    ]
    with pytest.raises(ValueError, match="ambiguous"):
        network_files(
            {"reporting_structure": [{"reporting_plans": plans}]}, "57129MN009"
        )


def test_skip_occupied_pair():
    db = ledger()
    db.execute(
        "insert into offering values('MN','p','c','old','57129','n','exact',9,9)"
    )
    merge(db, [("p", "c", "new", 5, 3, ["a"])], {})
    assert db.execute("select network,services from offering").fetchone() == ("n", 9)
    assert not db.execute("select * from supply_route").fetchall()


@pytest.mark.skipif(
    not SCORE.exists() or not BLUE.exists(),
    reason="Private retained packages unavailable",
)
def test_local_basket():
    db = ledger()
    db.executemany(
        "insert into imported values(?,?)",
        [("minnesota", str(PRIOR)), ("score", str(SCORE))],
    )
    with duckdb.connect(config={"threads": 1}) as d:
        d.read_parquet(str(PRIOR / "plans.parquet")).filter(
            "left(plan_id,5)='57129'"
        ).create_view("p")
        db.executemany(
            "insert into offering values(?,?,?,?,?,?,?,?,?)",
            d.execute(
                "select state,plan_id,county,network_name,'57129',null,null,0,0 from p"
            ).fetchall(),
        )
        db.executemany(
            "insert into official_supply values(?,?,?,?,?,?)",
            d.execute(
                "select state,plan_id,county,name,submission,0 from p"
            ).fetchall(),
        )
        db.executemany(
            "insert into catalog values(?,?,?,?,?)",
            d.execute("select distinct state,plan_id,year,null,null from p").fetchall(),
        )
        d.read_csv(str(AREA / "offerings.csv"), all_varchar=True).filter(
            "issuer='57129'"
        ).create_view("r")
        db.executemany(
            "insert into preliminary_area values(?,?,?,?,?)",
            d.execute(
                "select state,hios_id,county,partial::int,zips from r"
            ).fetchall(),
        )
        db.executemany(
            "insert into preliminary_plan values(?,?,?,?)",
            d.execute(
                "select distinct state,hios_id,network,service_area from r"
            ).fetchall(),
        )
    corroborate(db, BLUE)
    for folder in (BLUE, None):
        apply(db, folder)
        assert db.execute(
            "select count(*),count(distinct plan) from offering where network is not null"
        ).fetchone() == (600, 87)
        assert db.execute(
            "select count(distinct sha) from supply_route"
        ).fetchone() == (69,)
        assert db.execute("select count(*) from contribution").fetchone() == (600,)
    db.execute("update preliminary_area set partial=1")
    with pytest.raises(ValueError, match="Service area"):
        apply(db, None)

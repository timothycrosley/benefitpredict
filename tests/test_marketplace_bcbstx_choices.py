import sqlite3

import duckdb
import pytest

from scripts.marketplace_bcbstx_choices import audit, comparable, credit


def test_count_only_comparable_unambiguous_eins(monkeypatch):
    monkeypatch.setattr(audit, "role_pos", lambda code, role, places: places.split(","))
    with duckdb.connect(config={"threads": 1}) as db:
        db.execute("""create table kept as select '48001' county,'city' city,'99213' code,* from (values
   ('one','t123456780',100,'primary','11'),
   ('alias','t123456780',100,'primary','11'),
   ('two','t123456781',200,'primary','11,20'),
   ('three','t123456782',300,'primary','11'),
   ('three','t123456783',300,'primary','11'),
   ('four','t123456784',400,'primary','11'),
   ('four','t123456784',450,'primary','11'),
   ('five','t123456785',500,'specialist','11'),
   ('six','t123456786',500,'primary','20'),
   ('empty','t000000000',500,'primary','11')
  ) v(provider,org,cents,role,service_codes)""")
        comparable(db)
        assert db.execute("from counts").fetchall() == [("48001", "99213", 2)]


def test_limited_credit_and_parent_change():
    db = sqlite3.connect(":memory:")
    network, sha = audit.PANELS["BFT"][-2:]
    db.execute(
        "create table product_unit as select 'TX' state,'p' plan,'48001' county,? network,'99213' code,'negotiated' basis,? sha,4 price_links",
        (network, sha),
    )
    db.executescript("""
 create table rate_overlap_hold as select state,plan plan_id,county,network from product_unit;
 create table current_basket as select state,county,plan,network,1 current_services,0 three_negotiated_floor from product_unit;
 create table listing_quality as select state,county,plan,0 choices from current_basket;
 """)
    data = {"BFT": [("p", "48001", "99213", 4, 3)]}
    assert credit(db, data) == credit(db, data)
    assert db.execute(
        "select current_services,three_negotiated_floor,choices from current_basket join listing_quality using(state,county,plan)"
    ).fetchone() == (1, 1, 1)
    db.execute("update product_unit set price_links=3")
    with pytest.raises(ValueError, match="evidence drift"):
        credit(db, data)
    db.close()

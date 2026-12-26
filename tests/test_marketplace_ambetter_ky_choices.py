import sqlite3

import duckdb
import pytest

from scripts.marketplace_ambetter_ky_choices import NETWORK, audit, count_units, credit


def test_pos_role_setting_and_ein_conflicts():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table matches as select 'p' plan_id,'21001' county,'99213' code,* from (values
  ('a',500,'11','primary','outpatient'),
  ('a',500,'11','primary','outpatient'),
  ('b',600,'11','primary','outpatient'),
  ('c',600,'11','primary','outpatient'),
  ('c',650,'11','primary','outpatient'),
  ('d',600,'22','primary','outpatient'),
  ('e',600,'11','specialist','outpatient'),
  ('f',600,'11','primary','both')
  ) t(bill,cents,pos,role,setting)""")
        assert count_units(d) == [("p", "21001", "99213", 2)]


def test_requires_exact_parent_and_does_not_raise_service_count():
    db = sqlite3.connect(":memory:")
    db.execute(
        "create table product_unit as select 'KY' state,'p' plan,'21001' county,'99213' code,3 price_links,? network,? sha,'negotiated' basis",
        (NETWORK, audit.KY_SHA),
    )
    db.executescript("""
 create table rate_overlap_hold as select state,plan plan_id,county,network from product_unit;
 create table current_basket as select state,county,plan,network,1 current_services,0 three_negotiated_floor from product_unit;
 create table listing_quality as select state,county,plan,0 choices from current_basket;
 """)
    rows = [("p", "21001", "99213", 3)]
    assert credit(db, rows, rows) == credit(db, rows, rows)
    assert db.execute(
        "select current_services,three_negotiated_floor,choices from current_basket join listing_quality using(state,county,plan)"
    ).fetchone() == (1, 1, 1)
    db.execute("update product_unit set price_links=4")
    with pytest.raises(ValueError, match="product evidence"):
        credit(db, rows, rows)
    db.close()

import json
import sqlite3

import duckdb
import pytest

from scripts.marketplace_blue_designs import BLUE, PRIOR, RBIS, apply, verify_group


def test_reject_shared_name_with_different_limits():
    with pytest.raises(ValueError, match="Mixed CMS"):
        verify_group({"x": {"limit": 1}, "y": {"limit": 2}}, {"x": {}}, {})
    with pytest.raises(ValueError, match="one direct"):
        verify_group({"x": {}, "y": {}}, {"x": {}, "y": {}}, {})


@pytest.mark.skipif(not RBIS.exists(), reason="Private RBIS supplement unavailable")
def test_no_document_transfer():
    db = sqlite3.connect(":memory:")
    db.executescript("""
 create table imported(name primary key,version);
 create table official_supply(state,plan,county,name);
 create table offering(state,plan,county,name);
 """)
    db.execute("insert into imported values('minnesota',?)", (str(PRIOR),))
    with duckdb.connect(config={"threads": 1}) as d:
        d.read_parquet(str(PRIOR / "plans.parquet")).filter(
            "left(plan_id,5)='57129'"
        ).create_view("p")
        db.executemany(
            "insert into offering values(?,?,?,?)",
            d.execute("select state,plan_id,county,network_name from p").fetchall(),
        )
        db.executemany(
            "insert into official_supply values(?,?,?,?)",
            d.execute("select state,plan_id,county,name from p").fetchall(),
        )
    for folder in (BLUE, None):
        apply(db, folder)
        assert db.execute(
            "select count(*),count(distinct comparison_sha),sum(exact_summary),sum(county_count) from blue_design_corroboration"
        ).fetchone() == (95, 19, 19, 793)
        assert db.execute(
            "select count(*),sum(county_count) from blue_design_corroboration where not easy_compare and not exact_summary"
        ).fetchone() == (55, 418)
        for exact, detail in db.execute(
            "select exact_summary,detail from blue_design_corroboration"
        ):
            assert ("exact_source" in json.loads(detail)) == bool(exact)
    db.execute("delete from offering")
    with pytest.raises(ValueError, match="area identity"):
        apply(db, None)

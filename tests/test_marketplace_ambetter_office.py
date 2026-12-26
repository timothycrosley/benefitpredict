import duckdb
import pytest

from scripts.marketplace_ambetter_office import uniform


@pytest.mark.parametrize(
    "pos,setting,modifier,expiry,label,cents,safe",
    [
        ("11", "both", "", "2027-01-01", 2, 13, False),
        ("22,11", "outpatient", "", "2027-05-01", 2, 13, False),
        ("", "outpatient", "", "2027-01-01", 2, 13, False),
        ("11", "outpatient", "", None, 2, 13, False),
        ("11", "outpatient", "", "2027-01-01", 2, 12, True),
        ("22", "outpatient", "", "2027-01-01", 2, 13, True),
        ("11", "outpatient", "", "2026-12-31", 2, 13, True),
        ("11", "outpatient", "AF", "2027-01-01", 2, 13, True),
        ("11", "outpatient", "", "2027-01-01", 3, 13, True),
    ],
)
def test_uniform(pos, setting, modifier, expiry, label, cents, safe):
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            "create table labels as select * from (values (1,true),(2,false)) t(provider_group_id,eligible)"
        )
        d.execute(
            "create table rate_providers as select * from (values (1,1),(2,?)) t(rate_group_id,provider_group_id)",
            [label],
        )
        d.execute(
            """create table rates as select * from (values
         (1,'90839',12,'professional','ffs','negotiated','outpatient','CPT','','11',date '2028-01-01'),
         (2,'90839',?,'professional','ffs','negotiated',?,'CPT',?,?,?::date))
         t(rate_group_id,billing_code,negotiated_rate,billing_class,negotiation_arrangement,negotiated_type,setting,billing_code_type,modifiers,service_codes,expiration_date)""",
            [cents, setting, modifier, pos, expiry],
        )
        uniform(d)
        assert d.execute("from uniform").fetchall() == (
            [("90839", 1200)] if safe else []
        )


def test_review_has_no_admissions():
    import json
    import sqlite3

    from scripts.marketplace_ambetter_office import REPORT, apply

    if not REPORT.exists():
        pytest.skip("private review not mounted")
    db = sqlite3.connect(":memory:")
    summary = apply(db)
    assert summary == apply(db)
    assert summary["held_units"] == 1988 and summary["held_listings"] == 866
    assert summary["new_services"] == summary["new_listings"] == 0
    assert db.execute(
        "select name from sqlite_master where type='table'"
    ).fetchall() == [("held_ambetter_office",)]
    for (data,) in db.execute("select evidence from held_ambetter_office"):
        row = json.loads(data)
        assert row["credit"] == 0 and row["service_codes"] == "11"
        assert row["specialty"] and row["tier"] == "PREFERRED"
        assert row["business_name"] or row["status"] != "service capability unconfirmed"

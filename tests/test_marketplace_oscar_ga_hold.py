import json
import sqlite3

import pytest

from scripts import marketplace_oscar_ga_hold as hold


@pytest.fixture
def db(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
     create table offering(state,plan,county,issuer,network,basis,services,negotiated,scoped,denominator);
     create table rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped,primary key(state,plan_id,county));
     insert into offering values ('GA','A','13001','58081','G','network-name match',3,3,0,256),
     ('GA','B','13003','58081','O','network-name match',1,1,0,256),
     ('GA','C','13005','58081','O','network-name match',0,0,0,256),
     ('GA','X','13003','99999','other','verified',10,10,10,256),
     ('FL','D','12001','99999','G','verified',5,5,5,256);
     insert into rate_overlap_hold values ('NJ','P','34001','Y',1,1,1);
    """)
    for name in ("verified_unit", "product_unit", "product_component", "hospital_unit"):
        conn.execute(f"create table {name}(state,plan,county,network)")
    panels = {}
    for key, n in [("063", "G"), ("065", "O")]:
        rows = conn.execute(
            "select plan,county,issuer,network,basis,services,negotiated,scoped,denominator from offering where state='GA' and network=? order by plan,county",
            [n],
        ).fetchall()
        panels[key] = (n, hold.signature(rows))
    monkeypatch.setattr(hold, "PANELS", panels)
    monkeypatch.setattr(
        hold,
        "audit",
        lambda: {
            k: {"source_sha": k, "counts": {"baseline": [1, total, 1]}}
            for k, total in [("063", 3), ("065", 1)]
        },
    )
    yield conn
    conn.close()


def test_only_the_two_ga_networks(db):
    before = db.execute("select * from offering").fetchall()
    db.execute("begin")
    result = hold.apply(db)
    json.dumps(result)
    assert (result["listings"], result["priced_listings"], result["services"]) == (
        3,
        2,
        4,
    )
    assert db.execute(
        "select plan,services,negotiated,scoped from offering order by plan"
    ).fetchall() == [
        ("A", 0, 0, 0),
        ("B", 0, 0, 0),
        ("C", 0, 0, 0),
        ("D", 5, 5, 5),
        ("X", 10, 10, 10),
    ]
    assert db.execute(
        "select plan_id,services from rate_overlap_hold order by plan_id"
    ).fetchall() == [("A", 3), ("B", 1), ("C", 0), ("P", 1)]
    db.rollback()
    assert before == db.execute("select * from offering").fetchall()


@pytest.mark.parametrize(
    "table", ["verified_unit", "product_unit", "product_component", "hospital_unit"]
)
@pytest.mark.parametrize(("pid", "net"), [("B", "another"), ("unmapped", "O")])
def test_fail_on_overlap_even_if_plan_or_network_changed(db, table, pid, net):
    db.execute(f"insert into {table} values ('GA',?,'13003',?)", (pid, net))
    with pytest.raises(ValueError, match="overlap"):
        hold.apply(db)
    assert db.execute("select sum(services) from offering").fetchone() == (19,)
    assert db.execute("select count(*) from rate_overlap_hold").fetchone() == (1,)


def test_fail_on_equal_total_different_listing(db):
    db.execute("update offering set county='13009' where plan='C'")
    with pytest.raises(ValueError, match="baseline"):
        hold.apply(db)


def test_late_constraint_keeps_both_networks_unchanged(db):
    db.execute(
        "insert into rate_overlap_hold values('GA','C','13005','elsewhere',0,0,0)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        hold.apply(db)
    assert db.execute("select sum(services) from offering").fetchone() == (19,)
    assert db.execute("select count(*) from rate_overlap_hold").fetchone() == (2,)


def test_refuse_live_database(monkeypatch):
    class Live:
        def execute(self, query):
            assert query == "pragma database_list"
            return [
                (
                    0,
                    "main",
                    str(hold.ROOT / "reports/national-discovery/inventory.sqlite"),
                )
            ]

    monkeypatch.setenv("BP_REVIEW", "review-abcdefgh")
    with pytest.raises(ValueError, match="isolated"):
        hold.apply(Live())

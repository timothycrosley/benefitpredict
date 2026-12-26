import sqlite3
from decimal import Decimal

import pytest

from scripts.marketplace_hospital_products import attach
from scripts.marketplace_ne_billing import term


def test_only_unconditional_singleton_admission():
    row = {
        "billing_class": "institutional",
        "negotiated_type": "negotiated",
        "setting": "inpatient",
        "expiration_date": "9999-12-31",
        "service_code": [],
        "billing_code_modifier": [],
        "additional_information": "",
        "negotiated_rate": Decimal("1000.01"),
    }
    assert term([row]) == 100001
    for bad in (
        [],
        [row, row],
        [dict(row, additional_information="conditional")],
        [dict(row, negotiated_type="per diem")],
        [dict(row, negotiated_rate=Decimal("100.001"))],
    ):
        with pytest.raises(ValueError):
            term(bad)


def test_replayed_admission_is_unique_and_site_specific(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
    create table offering(state,county,plan,issuer,prior,services,network,basis);
    insert into offering values('NE','a','73102NE0080001','73102','missing route',0,null,null);
    create table catalog(year,plan,network,basis);
    create table supply_route(plan,county,network,basis,sha,primary key(plan,county,sha));
    create table evidence(plan,sha,basis,primary key(plan,sha,basis));
    create table term_plan(sha,plan,primary key(sha,plan));
    create table hospital_unit(state,county,plan,network,code,sha,basket,prior,primary key(state,county,plan,network,code,sha));
    create table facility(state,county,plan,npi,code,cents,sha,tier,updated,route,directory_sha,basket,routed);
    insert into facility values('NE','a','73102NE0080001','n','MS-DRG-788',55555,'file','t','date',null,'dir',1,0);
    create table contribution(metric,unit,team,proof,primary key(metric,unit,team,proof));
    """)
    pid = "73102NE0080001"
    site = {
        "plan_id": pid,
        "county": "a",
        "npi": "n",
        "tier": "t",
        "observed": "date",
        "ccn": "c",
    }
    report = {"sites": [site], "plans": {pid: {"counties": ["a"]}}}
    row = dict(
        site,
        state="NE",
        sha256="file",
        basket_unit="True",
        code="MS-DRG-788",
        cents="55555",
    )
    monkeypatch.setattr(
        "scripts.marketplace_hospital_products.verify_maternity", lambda *args: False
    )
    with pytest.raises(ValueError, match="Maternity site"):
        attach(db, "NE", "73102", "dir", report, [row], "proof")
    monkeypatch.setattr(
        "scripts.marketplace_hospital_products.verify_maternity", lambda *args: True
    )
    for _ in range(2):
        with db:
            attach(db, "NE", "73102", "dir", report, [row], "proof")
    assert db.execute("select count(*) from hospital_unit").fetchone() == (1,)
    assert db.execute("select count(*) from contribution").fetchone() == (1,)
    assert db.execute("select services,basis from offering").fetchone() == (
        0,
        "inferred product match",
    )
    for bad in (
        dict(row, cents="11111"),
        dict(row, tier="other"),
        dict(row, observed="other"),
    ):
        with pytest.raises(ValueError), db:
            attach(db, "NE", "73102", "dir", report, [bad], "proof")


def test_receipts_without_admissions(tmp_path):
    from scripts.marketplace_coordination import receipts

    db = sqlite3.connect(":memory:")
    ledger = tmp_path / "handoffs.jsonl"
    line = b'{"at":"2026-12-01T00:00:00Z","id":"NE","urls":["https://example.com/a?t=1"],"integrated":90}\n'
    ledger.write_bytes(line + line + b'{"partial":')
    for _ in range(2):
        assert receipts(db, ledger) == {
            "events": 1,
            "topics": 1,
            "reported_endpoints": 1,
            "incomplete": 1,
        }
    assert db.execute("select url from discovery_endpoint").fetchall() == [
        ("https://example.com/a",)
    ]
    assert not db.execute(
        "select name from sqlite_master where name='credited'"
    ).fetchall()


def test_inherited_facility_routes_require_billing_review():
    from scripts.marketplace_discovery import corroboration, hold_unverified_admissions

    with sqlite3.connect(":memory:") as db:
        corroboration(db, None, None)
        db.execute(
            "insert into hospital_unit values('MO','29029','p','net','c','s',1,0)"
        )
        db.execute(
            "insert into facility values('MO','29029','p','n','c',100,'s','t','d','net','ds',1,1)"
        )
        db.commit()
        with pytest.raises(ValueError, match="Replay existing"):
            corroboration(db, None, None)
        hold_unverified_admissions(db)
        assert not db.execute("select * from hospital_unit").fetchall()
        assert db.execute("select route,routed from facility").fetchall() == [(None, 0)]
        assert db.execute(
            "select state,plan,code,sha,reason from admission_hold"
        ).fetchall() == [("MO", "p", "c", "s", "unverified billing organization")]

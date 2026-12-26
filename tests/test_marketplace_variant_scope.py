import hashlib
import sqlite3

import pytest

from scripts import marketplace_variant_scope as mod

P = "36194FL0500001"
URL = "https://example.org/rate"
PIN = hashlib.sha256(URL.encode()).hexdigest()


def structure():
    return {
        "reporting_plans": [
            {
                "plan_id": P + f"{i:02d}",
                "plan_id_type": "HIOS",
                "plan_market_type": "group" if i else "individual",
            }
            for i in range(7)
        ],
        "in_network_files": [{"location": URL}],
    }


def test_mixed():
    doc = structure()
    doc["reporting_plans"].append({"plan_id": "36194FL041000100"})
    assert mod.review([doc], 0, {P: 6}, PIN) == URL


@pytest.mark.parametrize(
    "change", ["missing", "other", "flip", "duplicate", "alternate", "url"]
)
def test_recheck(change):
    doc = structure()
    plans = doc["reporting_plans"]
    if change == "missing":
        plans.pop(0)
    if change == "flip":
        plans[1]["plan_market_type"] = "individual"
    if change == "duplicate":
        plans.append(plans[1])
    if change == "alternate":
        doc["in_network_files"].append({"location": "new"})
    if change == "url":
        doc["in_network_files"][0]["location"] = "new"
    with pytest.raises(ValueError):
        mod.review([doc, structure()] if change == "other" else [doc], 0, {P: 6}, PIN)


@pytest.fixture
def db(monkeypatch):
    d = sqlite3.connect(":memory:")
    d.execute(
        "create table offering(state,plan,network,county,services,negotiated,scoped)"
    )
    d.execute(
        "create table rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped,primary key(state,plan_id,county))"
    )
    for t in (
        "verified_unit",
        "product_unit",
        "product_component",
        "hospital_unit",
        "clinician_unit",
        "official_supply",
    ):
        d.execute(f"create table {t}(plan)")
    records = []
    for i in range(35):
        p = f"36194FL050{i + 1:04d}" if i < 23 else f"42261UT006{i:04d}"
        net = "shared" if i < 23 else None
        records.append(
            (
                p,
                net,
                "index",
                "location",
                "2026-09-13",
                0,
                "digest" if net else None,
                URL,
                None,
                3,
                mod.REASON,
            )
        )
        d.execute("insert into offering values(?,?,?,?,5,4,3)", (p[5:7], p, net, "1"))
    d.execute("insert into offering values('FL','peer','shared','1',7,6,5)")
    monkeypatch.setattr(mod, "audit", lambda d: (records, (23, 23, 115)))
    yield d
    d.close()


def test_hold(db):
    assert mod.apply(db) == (23, 23, 115)
    assert db.execute(
        "select count(*),count(network) from variant_market_hold"
    ).fetchone() == (35, 23)
    assert db.execute(
        "select count(*),sum(services),sum(negotiated),sum(scoped) from rate_overlap_hold"
    ).fetchone() == (23, 115, 92, 69)
    assert db.execute(
        "select sum(services+negotiated+scoped) from offering where state='FL' and plan!='peer'"
    ).fetchone() == (0,)
    assert db.execute("select services from offering where plan='peer'").fetchone() == (
        7,
    )
    assert db.execute(
        "select sum(services) from offering where state='UT'"
    ).fetchone() == (60,)


def test_extra_evidence(db):
    db.execute("insert into product_component values(?)", (P,))
    with pytest.raises(ValueError, match="Independent"):
        mod.apply(db)
    assert db.execute("select count(*) from rate_overlap_hold").fetchone() == (0,)


def test_collision(db):
    db.execute(
        "insert into rate_overlap_hold values('FL','36194FL0500010','1','shared',4,1,0)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        mod.apply(db)
    assert db.execute("select count(*) from rate_overlap_hold").fetchone() == (1,)
    assert db.execute("select count(*) from offering where services=0").fetchone() == (
        0,
    )

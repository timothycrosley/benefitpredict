import sqlite3

import pytest

from scripts import marketplace_variant_only as m

PID = "52664OH1530030"


def sample(suffix):
    return {
        "reporting_plans": [
            {
                "plan_id": PID + suffix,
                "plan_id_type": "hios",
                "plan_market_type": "individual",
            }
        ],
        "in_network_files": [{"location": "A"}, {"location": "B"}],
    }


def test_preserve_peer():
    docs = [sample("04"), sample("06"), sample("05")]
    docs[0]["reporting_plans"].append(
        {
            "plan_id": "52664OH153003201",
            "plan_id_type": "hios",
            "plan_market_type": "individual",
        }
    )
    assert m.validate(docs, PID, ("04", "05", "06"), {"A", "B"}) == (
        [("04", 0), ("05", 2), ("06", 1)],
        ["52664OH1530032"],
    )


@pytest.mark.parametrize(
    "change", ["standard", "blank", "market", "other", "missing", "duplicate"]
)
def test_reject(change):
    docs = [sample("00")]
    if change == "standard":
        docs.append(sample("01"))
    if change == "blank":
        docs.append(sample(""))
    if change == "market":
        docs[0]["reporting_plans"][0]["plan_market_type"] = "group"
    if change == "other":
        docs[0]["in_network_files"][0]["location"] = "X"
    if change == "missing":
        docs.clear()
    if change == "duplicate":
        docs.append(sample("00"))
    with pytest.raises(ValueError):
        m.validate(docs, PID, ("00",), {"A", "B"})


@pytest.fixture
def db(monkeypatch):
    d = sqlite3.connect(":memory:")
    d.executescript("""create table routes(plan,url,basis);
 create table source(url,sha);
 create table evidence(plan,sha,basis);
 create table offering(state,plan,county,network,services,negotiated,scoped);
 create table rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped,primary key(state,plan_id,county));
 insert into offering values ('OH','52664OH1530030','39001','net',3,2,1),('OH','52664OH1530032','39001','net',3,2,1);
 """)
    for table in (
        "verified_unit",
        "product_unit",
        "product_component",
        "hospital_unit",
        "clinician_unit",
        "official_supply",
    ):
        d.execute(f"create table {table}(plan)")
    monkeypatch.setattr(
        m,
        "audit",
        lambda _: (
            [(PID, "net", "hash", "url", "date", "[]", "source", 1, "[]", "reason")],
            (1, 1, 3),
        ),
    )
    yield d
    d.close()


def test_retain_peer(db):
    assert m.apply(db) == (1, 1, 3)
    assert list(
        db.execute("select services,negotiated,scoped from offering order by plan")
    ) == [(0, 0, 0), (3, 2, 1)]
    assert list(db.execute("select plan_id,services from rate_overlap_hold")) == [
        (PID, 3)
    ]


def test_alternative(db):
    db.execute("insert into verified_unit values(?)", (PID,))
    with pytest.raises(ValueError):
        m.apply(db)
    assert not list(db.execute("select * from rate_overlap_hold"))


def test_source_guard(db):
    db.execute("insert into routes values(?,'A','exact')", (PID,))
    db.execute("insert into source values('A','digest')")
    db.execute("insert into evidence values(?,'digest','exact')", (PID,))
    pin = m.signature([("A", "digest")])
    assert m.sources(db, PID, 1, pin) == {"A"}
    db.execute("insert into evidence values(?,'alternate','inferred')", (PID,))
    with pytest.raises(ValueError):
        m.sources(db, PID, 1, pin)

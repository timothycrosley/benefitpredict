import sqlite3

from scripts import marketplace_portal_review as portal


def inventory():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table failure(url,reason);
        create table routes(url,plan,basis);
        create table classification(url primary key, category, finding);
        create table gap(plan,offerings,empty);
        create table attempts(url,status,reason,detail,at,seq);
        create table source(url,sha);
        create table asset(sha);
        insert into gap values ('X',18,9);
    """)
    return db


def test_residuals_are_exclusive_and_replay_preserves_failures():
    db = inventory()
    for url in (portal.FL, "unknown"):
        db.execute("insert into failure values (?,'unsupported format')", (url,))
        db.executemany(
            "insert into routes values (?,'X',?)", [(url, "exact"), (url, "portal")]
        )
    db.execute(
        "insert into attempts values (?,206,'unsupported format','HTML response',10,1)",
        (portal.FL,),
    )
    assert portal.apply(db)["exclusive"]["unreviewed"]["empty"] == 9
    db.execute(
        "insert into attempts values (?,403,'access restriction','403',1,2)",
        (portal.FL,),
    )
    result = portal.apply(db)
    assert result == portal.apply(db)
    assert result["exclusive"]["multiple"]["empty"] == 9
    assert result["raw"] == {"plans": 1, "offerings": 18, "empty": 9}
    assert db.execute("select category from portal_review").fetchall() == [
        ("access restriction",)
    ]
    assert db.execute("select count(*) from failure").fetchone() == (2,)
    assert db.execute("select count(*) from attempts").fetchone() == (2,)


def test_separate_hios_structures_require_retained_medical_asset(monkeypatch):
    db = inventory()
    individual = [
        {"plan_id": "X", "plan_id_type": "HIOS", "plan_market_type": "Individual"}
    ]
    links = [{"location": portal.LA, "description": code} for code in ("A", "B")]
    rows = [{"reporting_plans": individual, "in_network_files": links}]
    monkeypatch.setattr(portal, "index", lambda *_: rows)
    for suffix in ("dental.gz", "local_ffs_in-network.json.gz"):
        url = portal.LA + "/mrfs/" + suffix
        rows.append(
            {"reporting_plans": individual, "in_network_files": [{"location": url}]}
        )
        db.execute("insert into routes values (?,'X','exact')", (url,))
        db.execute("insert into source values (?,?)", (url, suffix))
        assert portal.classify(db, portal.LA, {"X"}) is None
        db.execute("insert into asset values (?)", (suffix,))
    assert portal.classify(db, portal.LA, {"X"})[0] == "portal"
    assert portal.classify(db, portal.LA, {"X", "Y"}) is None

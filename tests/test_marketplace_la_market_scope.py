import sqlite3

import pytest

from scripts import marketplace_la_market_scope as la


def test_mixed_schedule_is_specific_to_parent_id():
    pid = "19636LA0220020"
    url = la.source("H008")
    group = {"plan_id": pid, "plan_id_type": "HIOS", "plan_market_type": "Group"}
    peer = {**group, "plan_id": "19636LA0220019", "plan_market_type": "Individual"}
    rows = [
        {"reporting_plans": [group] * 8},
        {
            "reporting_plans": [group] * 4 + [peer],
            "in_network_files": [{"location": url}],
        },
    ]
    assert la.review(rows, pid, url) == (12, 4, 1)
    for alternative in (
        peer,
        {**group, "plan_id": pid + "01"},
        {**group, "plan_market_type": "Individual"},
    ):
        rows[0]["reporting_plans"][0] = alternative
        with pytest.raises(ValueError):
            la.review(rows, pid, url)


def test_hold_does_not_suppress_siblings_or_shared_network(monkeypatch):
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
          create table rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped,primary key(state,plan_id,county));
          create table offering(state,issuer,plan,county,network,services,negotiated,scoped);
        """)
        counts = [50, 4, 5, 5]
        data = [
            ("LA", "19636", pid, c, "same", 1, 1, 1)
            for pid, n in zip(la.TARGETS, counts, strict=True)
            for c in range(n)
        ]
        for i in range(6):
            data[i] = (*data[i][:5], 0, 0, 0)
        data[-1] = (*data[-1][:5], 7236, 7236, 7236)
        data.append(("LA", "19636", "19636LA0220019", 1, "same", 17, 17, 17))
        db.executemany("insert into offering values(?,?,?,?,?,?,?,?)", data)
        records = [
            (
                pid,
                "same",
                la.INDEX,
                la.INDEX_URL,
                "2026-12-01",
                sha,
                la.source(tag),
                "2026-11-03",
                12,
                4,
                1,
                la.REASON,
            )
            for pid, (tag, sha) in la.TARGETS.items()
        ]
        monkeypatch.setattr(la, "audit", lambda db: (records, (64, 58, 7293)))
        assert la.apply(db) == (64, 58, 7293)
        assert db.execute(
            "select count(*),sum(services>0),sum(services) from rate_overlap_hold"
        ).fetchone() == (64, 58, 7293)
        assert db.execute(
            "select plan,services from offering where services>0"
        ).fetchall() == [("19636LA0220019", 17)]
        assert db.execute("select count(*) from la_market_hold").fetchone() == (4,)

"""Private AZ018 guardrails. Synthetic database, no download or production writes."""

import sqlite3
from collections import Counter
from contextlib import closing

import pytest

from scripts import marketplace_az018_review as az


def test_places():
    assert az.eligible_places("99213", "primary", "11,99") == ("11",)
    for pos in ("CSTM-00", "", None, "11,", "xx", "99"):
        assert not az.eligible_places("99213", "primary", pos)
    assert not az.eligible_places("99213", "no_role", "11")


@pytest.mark.parametrize(
    "field",
    ["source", "plan", "issuer_title", "network", "summary", "year", "catalog_title"],
)
def test_invalid_design(field):
    meta = {
        "products": [az.PLAN[:10]],
        "group": "accepted",
        "hold": [],
        "sha256": az.SHA,
        "plan_file": az.PLAN_HASH,
        "network": az.NETWORK,
        "directory": ["shard", None, "sha"],
    }
    proof = {
        "private": True,
        "credit": 0,
        "year": 2027,
        "source": az.SHA,
        "network": az.NETWORK,
        "issuer_plan_hash": az.PLAN_HASH,
        "plan": az.PLAN,
        "meta": az.PINS["AZ018"][0],
        "projection": az.PROJECTION_SHA,
        "summary": "https://www.hioscar.com/hx/sbc?state=az&year=2027&hios="
        + az.PLAN
        + "-01",
        "catalog_title": az.NAME,
        "issuer_title": az.NAME.replace("Vision", "Visión"),
    }
    projection = proof | {"shard": "shard", "digest": "sha"}
    az.validate(proof, projection, meta)
    with pytest.raises(ValueError):
        az.validate(proof | {field: "changed"}, projection, meta)


def test_isolated_review(monkeypatch):
    monkeypatch.setattr(az, "hashfile", lambda p: az.PARENT)
    monkeypatch.setattr(az, "COUNTS", {"04013": (1, 1)})
    monkeypatch.setattr(
        az, "evidence", lambda d: Counter({("04013", "99213", "primary", "11"): 1})
    )
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""create table imported(name,version);insert into imported values('participation','example');
         create table current_basket(state,plan,canonical_plan,county,network,current_services,direct,inferred_product);""")
        db.execute(
            "insert into current_basket values('AZ',?,?,'04013',?,0,0,0)",
            (az.PLAN, az.PLAN, az.NETWORK),
        )
        assert az.review(db)["verified_gains"] == 0
        assert az.review(db)["units"] == 1
        assert db.execute("select links,source_sha from az018_review").fetchall() == [
            (1, az.SHA)
        ]
        assert db.execute(
            "select current_services,direct,inferred_product from current_basket"
        ).fetchall() == [(0, 0, 0)]
        db.execute("update current_basket set current_services=1")
        with pytest.raises(ValueError, match="overlaps"):
            az.review(db)
        monkeypatch.setattr(az, "hashfile", lambda p: "different")
        assert az.review(db) is None
        assert not db.execute(
            "select 1 from sqlite_master where name='az018_review'"
        ).fetchall()

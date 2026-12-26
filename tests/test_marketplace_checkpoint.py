import json
import sqlite3

import pytest

from scripts import marketplace_coordination as coordination
from scripts.marketplace_resume import checkpoint


def inventory():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table coverage_history(at real primary key,metrics text,inputs text);
        create table imported(name,version);
        insert into imported values('score','/private');
        insert into coverage_history values(1,'{}','{"score":"/private"}');
        create table current_basket(current_services,services,direct,direct_negotiated,inferred_product);
        insert into current_basket values (2,0,0,0,0);
    """)
    return db


def full(stamp):
    return {
        "generated_at": stamp,
        "current_basket": [
            {
                "listings": 1,
                "priced": 1,
                "additional_units": 2,
                "direct_services": 0,
                "direct_negotiated": 0,
                "product_services": 0,
            }
        ],
        "expanded": {"any_price_offerings": 1, "any_price_plans": 1, "plans": 1},
        "any_price_including_inferred": {"plans": 1, "offerings": 1},
    }


def test_partial_never_replaces_checkpoint(tmp_path):
    with inventory() as db:
        (tmp_path / "progress.json").write_text(json.dumps(full(1)))
        coordination.save_progress(db, tmp_path, {"running": True, "generated_at": 2})
        assert checkpoint(db, tmp_path) == (full(1), {"score": "/private"})
        assert json.loads((tmp_path / "progress.running.json").read_text())["running"]


def test_interrupted_publication_matches_history(tmp_path, monkeypatch):
    with inventory() as db:
        (tmp_path / "progress.json").write_text(json.dumps(full(1)))

        def interrupted(db, p):
            raise ValueError("before history")

        monkeypatch.setattr(coordination, "publish_local", interrupted)
        with pytest.raises(ValueError, match="before history"):
            coordination.save_progress(db, tmp_path, full(2))
        assert checkpoint(db, tmp_path)[0] == full(1)
        db.execute(
            "insert into coverage_history select 2,metrics,inputs from coverage_history where at=1"
        )
        assert checkpoint(db, tmp_path)[0] == full(2)
        db.execute("update imported set version='changed'")
        with pytest.raises(ValueError, match="inputs"):
            checkpoint(db, tmp_path)


def test_failed_validation_does_not_commit():
    with inventory() as db:
        coordination.validate_report(db, full(1))
        with pytest.raises(ValueError, match="Older"):
            coordination.validate_report(db, full(0))
        with pytest.raises(ValueError, match="Incomplete"):
            coordination.validate_report(db, {"running": True})
        stale = full(1)
        stale["expanded"]["any_price_offerings"] = 0
        with pytest.raises(ValueError, match="cohort"):
            coordination.validate_report(db, stale)
        db.execute("update current_basket set current_services=0")
        with pytest.raises(ValueError, match="Stale basket"):
            coordination.validate_report(db, full(1))


def test_complete_run_replaces_running_marker(tmp_path, monkeypatch):
    with inventory() as db:
        coordination.save_progress(db, tmp_path, {"running": True, "generated_at": 1})

        def save(db, p):
            db.execute(
                "insert into coverage_history select ?,metrics,inputs from coverage_history where at=1",
                [p["generated_at"]],
            )

        monkeypatch.setattr(coordination, "publish_local", save)
        coordination.save_progress(db, tmp_path, full(2))
        assert not (tmp_path / "progress.pending.json").exists()
        assert not json.loads((tmp_path / "progress.running.json").read_text())[
            "running"
        ]
        assert checkpoint(db, tmp_path)[0] == full(2)

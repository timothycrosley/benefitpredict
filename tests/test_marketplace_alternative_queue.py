"""Ensure private queue refreshes never credit conditional observations."""

import sqlite3
from contextlib import closing

import pytest

from scripts import marketplace_filter_review as review


def test_refresh_clears_superseded_scope():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table alternative_review(code text)")
        db.execute("insert into alternative_review values('99213')")
        db.execute("create table current_basket(current_services integer)")
        db.execute("insert into current_basket values(0)")
        assert review.refresh(db, False) is None
        assert not db.execute(
            "select 1 from sqlite_master where name='alternative_review'"
        ).fetchall()
        assert db.execute("select * from current_basket").fetchall() == [(0,)]


def test_atomic_queue(monkeypatch):
    def fail(db):
        db.execute("create table alternative_review(wrong text)")
        raise ValueError("Source changed")

    monkeypatch.setattr(review, "bind", fail)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table alternative_review(code text)")
        db.execute("insert into alternative_review values('99213')")
        with pytest.raises(ValueError, match="Source changed"):
            review.refresh(db, True)
        assert db.execute("select code from alternative_review").fetchall() == [
            ("99213",)
        ]

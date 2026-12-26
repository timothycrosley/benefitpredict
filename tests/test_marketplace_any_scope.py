import sqlite3

import pytest

from scripts.marketplace_any_scope import counts, overlap, reconcile

A = ("TN", "first", "001")
B = ("TN", "first", "002")
C = ("OK", "second", "003")
D = ("TX", "third", "004")


def test_repeated_plan_counts_once():
    result, stats = reconcile({A, B, C}, {A, B}, {B, C})
    assert counts(result) == {"plans": 2, "offerings": 2}
    assert stats["held_exgn"] == stats["restored_exgn"] == {"plans": 1, "offerings": 1}


def test_new_and_restored_do_not_duplicate():
    result, stats = reconcile({A, B, C}, {A, B}, {B, C, D}, {C})
    assert result == {B, C, D}
    assert stats["new_reviewed"]["offerings"] == 1
    assert stats["held_other"]["offerings"] == 0
    result, _ = reconcile({A, B, C}, {A, B}, {D}, {C})
    assert result == {D}


def test_conflicting_deductions():
    with pytest.raises(ValueError):
        reconcile({A}, {A}, set(), {A})
    with pytest.raises(ValueError):
        reconcile({A}, {D}, set())


def test_overlap_ignores_original_counts_and_stale_summaries():
    with sqlite3.connect(":memory:") as d:
        assert overlap(d) == (set(), set())
        d.executescript("""
         create table rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped);
         create table offering(state,plan,county,services);
         create table product_component(state,plan,county,new_service);
        """)
        d.executemany(
            "insert into rate_overlap_hold values (?,?,?,'net',4,4,1)", [A, B, C]
        )
        d.executemany(
            "insert into offering values (?,?,?,?)", [(*A, 0), (*B, 1), (*C, 0)]
        )
        d.executemany(
            "insert into product_component values (?,?,?,?)",
            [(*A, 0), (*C, 1), (*D, 1)],
        )
        assert overlap(d) == ({A, B, C}, {B, C})

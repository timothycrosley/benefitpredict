import sqlite3
from pathlib import Path

import pytest

from scripts import marketplace_ct_individual as ct


def test_exact_reported_ages_required():
    expected = {(ct.SILVER, "1")}
    rows = [
        {
            "state": "CT",
            "area": "1",
            "hios_id": ct.SILVER,
            "age_band": band,
            "monthly_cents": "12345",
            "tobacco_rule": "No Preference",
            "tobacco_monthly_cents": "",
        }
        for band in ct.AGES
    ]
    assert ct.schedules(rows, expected)[ct.SILVER, "1"]["21"] == 12345
    for bad in (
        rows[1:],
        rows + [rows[0]],
        rows[:-1] + [rows[-1] | {"area": "2"}],
        rows[:-1] + [rows[-1] | {"tobacco_monthly_cents": "12345"}],
    ):
        with pytest.raises(ValueError):
            ct.schedules(bad, expected)


def test_side_table_only(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript(
        "create table imported(name primary key,version);create table source(url,sha,primary key(url,sha));create table official_supply(state,plan,county,premium_ready);insert into official_supply values('CT','p','c',0);"
    )
    monkeypatch.setattr(ct, "audit", lambda folder: [("p", "c", "1", 51, "{}")])
    ct.apply(db, Path("fixture"))
    ct.apply(db, None)
    assert db.execute("select count(*) from ct_individual_review").fetchone() == (1,)
    assert db.execute("select premium_ready from official_supply").fetchone() == (0,)

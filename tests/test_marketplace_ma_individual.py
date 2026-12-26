import sqlite3
from pathlib import Path

import pytest

from scripts import marketplace_ma_individual as ma


def test_county_prefix_requires_land_and_respects_state_boundary():
    def item(c, z, land=1):
        return {"GEOID_COUNTY_20": c, "GEOID_ZCTA5_20": z, "AREALAND_PART": str(land)}

    places, held = ma.intersections(
        [
            item("25005", "02719"),
            item("25005", "02861"),
            item("25005", "02718", 0),
            item("25027", "02719"),
            item("44001", "02719"),
        ],
        {"027": "6"},
    )
    assert places == {("25005", "027"): {"02719"}, ("25027", "027"): {"02719"}}
    assert held == {("25005", "02861")}
    with pytest.raises(ValueError):
        ma.intersections([item("25005", "2719")], {"027": "6"})


def test_tobacco_missing_remains_unknown():
    row = {
        "hios_id": "p",
        "area": "1",
        "age_band": "64 and over",
        "monthly_cents": "10000",
        "tobacco_monthly_cents": "",
        "tobacco_rule": "No Preference",
        "source": "schedule",
    }
    assert ma.schedule([row]) == {
        ("p", "1", "64+"): (10000, None, "No Preference", "schedule")
    }
    for bad in (
        [row, row],
        [row | {"tobacco_monthly_cents": "10000"}],
        [row | {"tobacco_rule": "Smoker"}],
        [row | {"age_band": "14"}],
    ):
        with pytest.raises(ValueError):
            ma.schedule(bad)


def test_audit_only_resume(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute("create table imported(name primary key,version)")
    ma.apply(db, None)
    monkeypatch.setattr(
        ma,
        "audit",
        lambda db, folder: (
            [("p", "held", 0, "{}")],
            [("25005", "027", "6", '["02719"]')],
        ),
    )
    ma.apply(db, Path("retained"))
    ma.apply(db, None)
    assert db.execute("select count(*) from ma_zip_review").fetchone() == (1,)
    assert db.execute("select reason,bands from ma_schedule_review").fetchall() == [
        ("held", 0)
    ]

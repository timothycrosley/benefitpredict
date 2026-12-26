import sqlite3

import pytest

from scripts import marketplace_nv_identity as nv

TARGET = {
    "hios_id": "45142NV0100001",
    "county": "32003",
    "name": "Battle Born State Plan Ambetter PCP Referral Required Bronze",
    "age21_monthly_cents": "43413",
    "rating_area": "1",
    "prior_id": "45142NV0130001",
    "filing": "URR-45142NV-2027-10",
    "network": "NVN002",
    "service_area": "NVS002",
}
RECORD = {
    "reported_plan": TARGET["hios_id"],
    "linked_plan": None,
    "county": "32003",
    "detail_page": "test",
    "record": "2871332",
    "cells": [
        TARGET["name"],
        "Expanded Bronze",
        "Yes",
        "Yes",
        "Clark",
        "",
        "$434.13",
        "6150",
        "Combined",
    ],
    "approval_sha256": "9de9233803acec3a91a879cb0519ce04212f4a5f2c090532a03f069149109d47",
}
OLD = {
    "name": TARGET["name"],
    "metal": "Bronze",
    "hsa": True,
    "ded": [6150],
    "rates": {"1": [0] * 7 + [43413]},
}


def test_full_approval_and_hash():
    nv.approval(RECORD, TARGET, OLD, "Clark County", "test")
    with pytest.raises(ValueError):
        nv.approval(
            {**RECORD, "approval_sha256": ""}, TARGET, OLD, "Clark County", "test"
        )


@pytest.mark.parametrize(
    ("index", "wrong"),
    [(2, "No"), (3, "No"), (4, "Nye"), (5, "89101"), (6, "$434.12"), (7, "6160")],
)
def test_changed_approval_rejected(index, wrong):
    cells = RECORD["cells"].copy()
    cells[index] = wrong
    with pytest.raises(ValueError):
        nv.approval({**RECORD, "cells": cells}, TARGET, OLD, "Clark County", "test")


def test_no_id_replacement_and_resume(tmp_path, monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table imported(name primary key,version);
        create table offering(state,county,plan,issuer,carrier);
        create table filing(state,plan,carrier,name,submission);
    """)
    db.execute(
        "insert into offering values('NV','32003',?,'45142',?)",
        (TARGET["prior_id"], nv.RELEASE),
    )
    for k in ("prior_id", "hios_id"):
        db.execute(
            "insert into filing values('NV',?,?,?,?)",
            (TARGET[k], nv.CARRIER, TARGET["name"], TARGET["filing"]),
        )
    monkeypatch.setattr(
        nv, "checked", lambda folder: [TARGET] if folder == tmp_path else None
    )
    nv.apply(db, None)
    nv.apply(db, tmp_path)
    nv.apply(db, None)
    assert db.execute("select status,prior_id,hios_id from nv_identity").fetchall() == [
        ("verified", TARGET["prior_id"], TARGET["hios_id"])
    ]
    assert db.execute("select plan from offering").fetchall() == [(TARGET["prior_id"],)]
    db.execute("delete from filing")
    nv.apply(db, None)
    assert db.execute("select status from nv_identity").fetchall() == [("held",)]

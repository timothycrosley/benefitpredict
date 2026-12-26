import sqlite3
from pathlib import Path

import pytest

from scripts import marketplace_me_exchange as me


def test_contract_requires_explicit_exchange_variants_and_form():
    ids = ["48396ME0710122", "48396ME0710123", "48396ME0710124"]
    vids = [p + "-01" for p in ids]
    title = "Anthem Clear Choice Silver X Tiered 6000"
    body = (
        "CERTIFICATE OF COVERAGE "
        + title
        + " Other"
        + "\f" * 10
        + "11 SCHEDULE OF COST SHARE AND BENEFITS "
        + title
        + " HIOS Plan ID: "
        + " ".join(vids)
        + " ME_ONHIX_HMO_01-27 00Z2"
    )
    assert me.inspect_contract(body, "00Z2", title, ids) == vids
    for bad in [
        body.replace("-01", "-00"),
        body.replace("01-27", "01-26"),
        body.replace("00Z2", "00Z3"),
        body.replace(vids[2], vids[1]),
        body.replace("ONHIX", "OFFHIX"),
        body.replace("Other", "Off MP Twin"),
        body + "\f48396ME0710125-01",
    ]:
        with pytest.raises(ValueError):
            me.inspect_contract(bad, "00Z2", title, ids)


def test_replay_and_conflict(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table source(url,sha,primary key(url,sha));
        create table imported(name primary key,version);
        create table official_resource(plan,kind,label,url,status);
        create table contribution(metric,unit,team,proof,primary key(metric,unit,team,proof));
    """)
    me.apply(db, None)
    docs = {"48396ME0710122-01": {"source": "url", "source_sha": "hash"}}
    monkeypatch.setattr(me, "audit", lambda db, folder: docs)
    me.apply(db, Path("fixture"))
    me.apply(db, None)
    assert db.execute("select plan,kind,label from official_resource").fetchall() == [
        ("48396ME0710122", "EOC", "48396ME0710122-01")
    ]
    assert db.execute("select metric from contribution").fetchall() == [
        ("document_binding",)
    ]
    docs["48396ME0710122-01"]["source_sha"] = "different"
    with pytest.raises(ValueError, match="Conflicting"):
        me.apply(db, None)

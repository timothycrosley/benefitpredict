import sqlite3

import pytest

from scripts import marketplace_nj_identity as nj

PID = "91762NJ0070007"
LOCAL = "NJ27-54998"


def example():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table imported(name primary key,version);
        create table offering(state,county,plan,issuer,carrier,name);
        create table filing(state,plan,carrier,name,submission);
        insert into offering values('NJ','34001','NJ27-54998','NJ27-','AmeriHealth','Local Value');
    """)
    db.execute(
        "insert into filing values('NJ',?,?,?,?)",
        (PID, nj.CARRIERS["91762"][1], "HMO", "review"),
    )
    return db


def fixture():
    return {
        ("34001", LOCAL): (
            PID,
            {
                "issuer": "91762",
                "carrier": "AmeriHealth",
                "filing": "review",
                "name": "HMO",
            },
            "Local Value",
        )
    }


def test_apply_and_resume_without_moving_keys(tmp_path, monkeypatch):
    db = example()
    nj.apply(db, None)
    monkeypatch.setattr(
        nj, "checked", lambda folder: fixture() if folder == tmp_path else None
    )
    nj.apply(db, tmp_path)
    nj.apply(db, None)
    assert db.execute("select local_id,hios_id,status from nj_identity").fetchall() == [
        (LOCAL, PID, "verified")
    ]
    assert db.execute("select plan from offering").fetchall() == [(LOCAL,)]


@pytest.mark.parametrize(
    "statement",
    [
        "delete from filing",
        "insert into filing select * from filing",
        "update offering set carrier='Other'",
        "insert into offering values('NJ','34001','91762NJ0070007','91762','AmeriHealth','Local Value')",
    ],
)
def test_ambiguous_held(statement):
    db = example()
    db.execute(statement)
    (row,) = nj.reconcile(db, fixture())
    assert row[5] == "held" and row[6]


def test_changed_pin_rejected(tmp_path):
    (tmp_path / "ids.json").write_text("{}")
    with pytest.raises(ValueError, match="review changed"):
        nj.checked(tmp_path)

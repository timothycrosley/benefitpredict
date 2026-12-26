import sqlite3

import duckdb
import pytest

from scripts.marketplace_aspirus import apply
from scripts.marketplace_minnesota_hp import PRIOR

FOLDER = PRIOR.parent / "mn2027aspirus-akcoh90e"


def ledger():
    db = sqlite3.connect(":memory:")
    db.executescript("""
 create table imported(name primary key,version);
 create table official_supply(state,plan,county,name,standard_benefits,premium_ready);
 create table official_benefit(plan primary key,terms);
 create table offering(state,plan,county,name);
 create table contribution(metric,unit,team,proof,primary key(metric,unit,team,proof));
 create table official_resource(plan,kind,label,url,status);
 create table source(url,sha,primary key(url,sha));
 create table attempts(origin,seq,url,stage,at,status,reason,detail,sha,bytes,seconds,primary key(origin,seq));
 """)
    return db


def test_no_implicit_import(tmp_path):
    db = ledger()
    apply(db, None)
    (tmp_path / "metadata.json").write_text("{}")
    with pytest.raises(ValueError, match="Changed Aspirus"):
        apply(db, tmp_path)
    assert not db.execute("select * from imported").fetchall()


@pytest.mark.skipif(not FOLDER.exists(), reason="Private SSD supplement not mounted")
def test_aspirus_package():
    db = ledger()
    with pytest.raises(ValueError, match="matching Minnesota"):
        apply(db, FOLDER)
    db.execute("insert into imported values('minnesota',?)", (str(PRIOR),))
    with duckdb.connect(config={"threads": 1}) as d:
        d.read_parquet(str(PRIOR / "plans.parquet")).filter(
            "plan_id like '19541%'"
        ).create_view("p")
        db.executemany(
            "insert into official_supply values(?,?,?,?,?,?)",
            d.execute(
                "select state,plan_id,county,name,easy_compare,premium_ready from p"
            ).fetchall(),
        )
        db.executemany(
            "insert into offering values(?,?,?,?)",
            d.execute("select state,plan_id,county,network_name from p").fetchall(),
        )
        db.executemany(
            "insert into official_benefit values(?,?)",
            d.execute(
                "select plan_id,to_json(b) from read_parquet(?) b where plan_id like '19541%'",
                [str(PRIOR / "benefits.parquet")],
            ).fetchall(),
        )
    db.commit()
    previous = db.execute("select * from official_benefit").fetchall()
    db.execute("update offering set name='wrong'")
    with pytest.raises(ValueError, match="network mismatch"):
        apply(db, FOLDER)
    db.rollback()
    for folder in [FOLDER, None]:
        apply(db, folder)
        assert db.execute(
            "select sum(standard_benefits),sum(premium_ready) from official_supply"
        ).fetchone() == (60, 0)
        assert db.execute("select count(*) from official_resource").fetchone() == (36,)
        assert db.execute("select count(*) from contribution").fetchone() == (45,)
        terms = db.execute("select * from official_benefit").fetchall()
        assert len(terms) == 12 and set(previous) <= set(terms)
        assert db.execute("select count(*) from source").fetchone() == (16,)
        assert db.execute("select count(*) from attempts").fetchone() == (18,)

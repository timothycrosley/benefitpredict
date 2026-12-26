import sqlite3

import pytest

from scripts import marketplace_il_areas as il


def candidate():
    return {
        "county": "17031",
        "hios_id": "27833IL0140019",
        "name": "Everyday Gold Open",
        "rbis_name": "Everyday Gold Open",
        "issuer": "27833",
        "network": "ILN001",
        "service_area": "ILS002",
        "all_candidates_agree": True,
        "filing": "URR-27833IL-2027-10",
        "network_label": "Ambetter Open",
    }


def test_wrong_area_cannot_be_expanded():
    r = candidate()
    assert il.eligible(r, {})[0]
    with pytest.raises(ValueError):
        il.eligible({**r, "county": "17097"}, {})
    for change in (
        {"rbis_name": "changed"},
        {"all_candidates_agree": False},
        {"issuer": "36096", "network": "ILN008"},
        {"issuer": "36096", "network": "ILN002"},
        {"issuer": "42529"},
    ):
        assert not il.eligible({**r, **change}, {})[0]


def test_skip_conflicting_oscar_design():
    r = {**candidate(), "issuer": "11574", "hios_id": "11574IL0010045"}
    assert not il.eligible(r, {"plans": {r["hios_id"]: {"name_conflict": True}}})[0]


def ledger():
    db = sqlite3.connect(":memory:")
    db.executescript("""
      create table imported(name primary key,version);
      create table catalog(state,year,plan,carrier,network,name,basis);
      create table offering(state,county,plan,issuer,carrier,network,name,basis,prior,services,negotiated,scoped,weight,denominator,primary key(state,plan,county));
      create table official_supply(state,county,plan,name,metal,formulary,standard_benefits,premium_ready,zip_status,sha,rucc,choices,submission,primary key(state,plan,county));
      create table listing_proof(plan,county,detail,primary key(plan,county));
      create table official_benefit(plan primary key,terms);
      create table source(url,sha,primary key(url,sha));
      create table contribution(metric,unit,team,proof,primary key(metric,unit,team,proof));
    """)
    return db


def test_apply_resume_no_rate_or_network_inference(monkeypatch, tmp_path):
    db = ledger()
    il.apply(db, None)
    r = candidate()
    pid = r["hios_id"]

    def prepare(db, folder):
        assert folder == tmp_path
        return (
            [(pid, r["county"], "Gold", r)],
            [(pid, "17001", "hold")],
            {pid: {"source": "test", "source_sha": "sha"}},
        )

    monkeypatch.setattr(il, "prepare", prepare)
    monkeypatch.setattr(
        il,
        "geography",
        lambda d: d.execute(
            "create table geo as select 'IL' state_code, '17031' county,1 rucc"
        ).execute("alter table geo rename state_code to state"),
    )
    il.apply(db, tmp_path)
    il.apply(db, None)
    assert db.execute(
        "select premium_ready,zip_status,standard_benefits from official_supply"
    ).fetchall() == [(0, "unverified", 1)]
    assert db.execute(
        "select network,basis,negotiated,prior from offering"
    ).fetchall() == [(None, None, 0, il.LABEL)]
    assert db.execute("select count(*) from contribution").fetchone() == (2,)
    assert db.execute("select count(*) from listing_proof").fetchone() == (1,)
    assert db.execute("select count(*) from il_area_hold").fetchone() == (1,)


def test_conflict_rollback(tmp_path):
    db = ledger()
    r = candidate()
    pid = r["hios_id"]
    db.execute("insert into listing_proof values(?,?,'{}')", (pid, r["county"]))
    db.commit()
    with pytest.raises(ValueError, match="Listing conflict"):
        il.merge(db, tmp_path, [(pid, r["county"], "Gold", r)], [], {}, {"17031": 1})
    assert db.execute("select count(*) from offering").fetchone() == (0,)
    assert db.execute("select count(*) from imported").fetchone() == (0,)

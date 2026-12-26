import sqlite3
from pathlib import Path

import pytest

from scripts import marketplace_il_routes as il

PID = "36096IL0990122"
NET = "231af5072289b71d3400"


def test_prior_area_and_county_are_indispensable():
    r = {
        "hios_id": PID,
        "county": "17031",
        "file_key": PID[:10] + "/ILN009",
        "network": "ILN009",
        "zips": "",
        "service_area": "ILS019",
        "prior_status": "priced",
        "tier": "inferred_continuing",
        "relation": "same plan network area and ZIPs",
        "basket": 4,
        "comparable": 1,
    }
    old = {PID: ("ILN009", "ILS019", {"17031"})}
    keys = {(PID, "17031", NET)}
    counts = {("17031", NET): (4, 1)}
    assert il.eligible(r, old, keys, counts)
    for tier in ("inferred_product_only", "no_local_evidence"):
        assert not il.eligible(dict(r, tier=tier), old, keys, counts)
    for changes in (
        {"county": "17033"},
        {"service_area": "other"},
        {"zips": "60601"},
        {"network": "ILN008"},
        {"basket": 5},
        {"comparable": 2},
        {"prior_status": "unknown"},
    ):
        with pytest.raises(ValueError):
            il.eligible(r | changes, old, keys, counts)
    with pytest.raises(ValueError):
        il.eligible(r, old, set(), counts)
    with pytest.raises(ValueError):
        il.eligible(r, {}, keys, counts)


def test_resume_inferred_only(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
     create table imported(name primary key,version);
     create table catalog(state,year,plan,network,basis);
     create table offering(state,plan,county,network,basis,services,negotiated,scoped,weight);
     create table official_supply(state,plan,county,choices,premium_ready);
     create table source(url,sha,primary key(url,sha));
     create table contribution(metric,id,owner,sha,primary key(metric,id));
     insert into catalog values ('IL',2027,'36096IL0990122',null,null);
     insert into offering values ('IL','36096IL0990122','17031',null,null,0,0,0,0);
     insert into offering values ('IL','36096IL0990122','17033',null,null,0,0,0,0);
     insert into official_supply values ('IL','36096IL0990122','17031',0,0);
    """)
    il.apply(db, None)

    def audit(conn, path):
        assert path == Path("fixture")
        return (
            [(PID, "17031", NET, 4, 1, "h")],
            {"index": "url", "sha256": "digest"},
            {NET: {"source": "rate", "sha256": "h"}},
        )

    monkeypatch.setattr(il, "audit", audit)
    il.apply(db, Path("fixture"))
    il.apply(db, None)
    assert db.execute(
        "select basis,services,negotiated,scoped,weight from offering order by county"
    ).fetchall() == [("inferred product match", 4, 4, 0, 0), (None, 0, 0, 0, 0)]
    assert db.execute(
        "select choices,premium_ready from official_supply"
    ).fetchall() == [(1, 0)]
    assert db.execute("select metric from contribution").fetchall() == [
        ("supplemental_inferred",)
    ]
    db.execute("update supply_route set sha='other'")
    with pytest.raises(ValueError, match="resume"):
        il.apply(db, None)

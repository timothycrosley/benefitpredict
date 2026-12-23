import json
from datetime import date
from unittest.mock import patch

import duckdb

from scripts import national_schedules as schedules


def test_rules():
    row = {
        "schedule": "AVERASDDirectConnect",
        "plans": ["a"],
        "requiredNetwork": "A",
        "requiredNamePrefix": "Direct",
    }
    assert schedules.applies("SD", row, "a", "A", "Direct Silver")
    for key in ("facilityOnly", "benchmarkOnly", "derived", "parts"):
        assert not schedules.applies(
            "SD", {**row, key: True}, "a", "A", "Direct Silver"
        )
    assert not schedules.applies("SD", row, "a", "B", "Direct Silver")
    assert not schedules.applies("SD", row, "a", "A", "Other")
    assert not schedules.applies("SD", row, "b", "A", "Direct Silver")
    assert not schedules.applies("RI", row, "a", "A", "Direct Silver")


def test_county_links(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "build/pricecheck19"
    source.mkdir(parents=True)
    csv = source / "sources.csv"
    csv.write_text("sha256,source_without_query\nabc,https://issuer/path\n")
    (tmp_path / "NJ").mkdir()
    (tmp_path / "NJ/abc.parquet").touch()
    (tmp_path / "abc").mkdir()
    meta = tmp_path / "abc/meta.json"
    meta.write_text(
        json.dumps(
            {"last_updated_on": "2026-12-01", "checks": [{"missing_rosters": 0}]}
        )
    )
    row = {
        "schedule": "OSCNJ002",
        "products": ["23818NJ001"],
        "source": "https://issuer/path?key=temp",
        "date": "2026-12-01",
    }
    path = tmp_path / "34003.json"
    with (
        duckdb.connect() as db,
        patch.multiple(schedules, DIRECTORY=tmp_path, BASE=tmp_path, OUT=tmp_path),
    ):
        db.execute("""create table plans as select * from (values
           ('34003','23818NJ0010001','','Silver',2027,null::varchar,null::varchar),
           ('34003','23818NJ0010001','','Silver',2026,null,null),
           ('34005','23818NJ0010001','','Silver',2027,null,null),
           ('34003','23818NJ0010002','','Silver',2027,'existing','exact'))
           t(county,plan_id,network_name,name,year,network,evidence)""")
        db.execute(
            "create table files(network varchar,digest varchar,snapshot date,scope varchar)"
        )
        path.write_text(json.dumps([{**row, "date": "2026-11-30"}]))
        assert not schedules.supplement(db, "NJ", date(2026, 12, 20))
        path.write_text(json.dumps([row]))
        assert len(schedules.supplement(db, "NJ", date(2026, 12, 20))) == 1
        assert db.execute(
            "select county,year from plans where evidence='inferred county schedule'"
        ).fetchall() == [("34003", 2027)]
        assert db.execute(
            "select network from plans where evidence='exact'"
        ).fetchone() == ("existing",)
        assert db.execute("select scope from files").fetchone() == (
            "provider scope unverified",
        )

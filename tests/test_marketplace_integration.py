import hashlib
import json
import sqlite3

import duckdb
import pytest

from benefitpredict import Dataset
from scripts import national_pa
from scripts.marketplace_coordination import credit
from scripts.marketplace_issuer_areas import areas


def test_first_credit_survives_rerun_and_multiple_proofs():
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
        create table current_units(metric,unit);
        create table contribution(metric,unit,team,proof);
        create table credited(metric,unit,team,primary key(metric,unit));
        insert into current_units values('area','a'),('area','b'),('terms','a');
        insert into contribution values('area','a','discovery','1'),('area','a','discovery','2'),('area','c','discovery','3');
        """)
        credit(db)
        db.execute("insert into contribution values('area','b','discovery','4')")
        credit(db)
        assert db.execute("select * from credited order by metric,unit").fetchall() == [
            ("area", "a", "discovery"),
            ("area", "b", "integration"),
            ("terms", "a", "integration"),
        ]


def test_independent_city():
    assert areas("VA", "Fairfax, and Fairfax city") == {"51059", "51600"}
    with pytest.raises(ValueError):
        areas("VA", "Fairfax, FAIRFAX")


def test_perry_unformatted_price(monkeypatch):
    pid = "16481PA0050125"
    row = [
        (1, 10, pid),
        (3, 10, "On/Off"),
        (15, 1, "Lebanon"),
        (25, 1, "Perry"),
        (15, 10, "$514.40"),
        (26, 10, "514.4"),
    ]
    monkeypatch.setattr(national_pa, "words", lambda *_: [row])
    monkeypatch.setattr(national_pa, "product", lambda *_: pid)

    def read(page):
        return [
            r[1]
            for r in national_pa.matrix(
                None,
                "upmchn",
                [""] * (page - 1) + ["RATES FOR AGE 21"],
                {"lebanon": ("42075", "9"), "perry": ("42099", "9")},
                {(pid, "9"): [51440] * 50 + [154320]},
            )
        ]

    assert read(70) == ["42075", "42099"]
    assert read(71) == ["42075"]
    row[-1] = (26, 10, "514.41")
    with pytest.raises(AssertionError):
        read(70)


def test_local_premium_bands(tmp_path):
    folder = tmp_path / "NM"
    folder.mkdir()
    path = folder / "individual.parquet"
    with duckdb.connect() as d:
        d.execute(
            """copy (select 'NM' as state,2027 as "year",'35001' as county,'p' as plan_id,null as standard_terms,* from (values ('0-14',101,102),('15',103,104),('64+',105,106)) t(age_band,monthly_cents,tobacco_monthly_cents)) to ? (format parquet)""",
            [str(path)],
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {"individual": {"NM": hashlib.sha256(path.read_bytes()).hexdigest()}}
        )
    )

    def rate(age, tobacco=False):
        return next(
            iter(
                Dataset(folder).individual_premiums(
                    county="35001", age=age, year=2027, tobacco=tobacco
                )
            )
        )["gross_cents"]

    assert [rate(14), rate(15), rate(64), rate(75, True)] == [101, 103, 105, 106]
    for invalid in [-1, True, 15.5]:
        with pytest.raises(ValueError):
            rate(invalid)
    path.write_bytes(b"bad")
    with pytest.raises(ValueError, match="checksum"):
        rate(15)


def test_gzip_ignores_mime_but_checks_groups(tmp_path):
    import gzip

    from scripts.marketplace_medical_gzip import networks

    raw = tmp_path / "test.html"
    raw.write_bytes(b"<html>")
    with pytest.raises(ValueError):
        networks(raw)

    def group(i, npi):
        return {
            "provider_group_id": i,
            "network_name": ["A"],
            "provider_groups": [{"npi": [npi]}],
        }

    def write(groups):
        raw.write_bytes(
            gzip.compress(json.dumps({"provider_references": groups}).encode())
        )

    write([group(1, 1234567890), group(2, 0)])
    assert networks(raw) == ({"1": ["A"]}, {"2": ["A"]})
    write([group(1, 0), group(1, 1234567890)])
    with pytest.raises(ValueError):
        networks(raw)
    write([])
    with pytest.raises(ValueError):
        networks(raw)


def test_first_service_resolves_empty_gap_without_direct_credit(monkeypatch):
    from scripts.marketplace_discovery import open_db
    from scripts.marketplace_workers import rank

    monkeypatch.setattr("scripts.marketplace_workers.admissions", list)
    db = open_db(":memory:")
    db.executescript("""
      create table lead(plan,url);
      insert into offering values('KY','a','p','i','carrier','net','n','inferred product match','missing route',0,0,0,80,10);
      create table product_component(state,plan,county,network,code,new_service);
      create table hospital_unit(state,plan,county,network,code,basket,prior);
      insert into product_component values('KY','p','a','net','c',1),('KY','p','a','net','c',1),('KY','p','a','net','d',0);
      insert into hospital_unit values('KY','p','a','net','c',1,0);
    """)
    for _ in range(2):
        rank(db)
        assert db.execute("select added from added_service").fetchall() == [(1,)]
        assert db.execute(
            "select empty,scoped_negotiated_lower_bound from gap"
        ).fetchone() == (0, 0)
    db.close()


def test_canonical_county_alias_blocks_price_inheritance():
    from scripts.marketplace_aliases import refresh
    from scripts.marketplace_discovery import open_db

    db = open_db(":memory:")
    db.executescript("""
        create table contribution(metric,unit,team,proof,primary key(metric,unit));
        insert into imported values('nv_identity','v1');
        create table nv_identity(county,prior_id,hios_id,issuer,status,evidence);
        insert into nv_identity values('32003','45142NV0130001','45142NV0100001','45142','verified','proof');
        insert into offering values('NV','32003','45142NV0130001','45142','carrier',null,'label',null,'missing route',0,0,0,1,256);
    """)
    refresh(db)
    assert db.execute("select plan,original from canonical_offering").fetchone() == (
        "45142NV0100001",
        "45142NV0130001",
    )
    db.execute("update offering set services=2")
    with pytest.raises(ValueError, match="fresh evidence"):
        refresh(db)
    db.close()


def test_zip_prefix_and_missing_tobacco(tmp_path):
    folder = tmp_path / "AK"
    folder.mkdir()
    path = folder / "individual.parquet"
    with duckdb.connect() as d:
        d.execute(
            """copy (select 'AK' as state,2027 as "year",'02013' as county,'p' as plan_id,null as standard_terms,
        '21' as age_band, null::integer as tobacco_monthly_cents,* from (values ('995',101),('996',502)) t(zip3,monthly_cents)) to ? (format parquet)""",
            [str(path)],
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "requires_zip3": True,
                "individual": {"AK": hashlib.sha256(path.read_bytes()).hexdigest()},
            }
        )
    )

    def rates(prefix, tobacco=False):
        return [
            r["gross_cents"]
            for r in Dataset(folder).individual_premiums(
                county="02013", year=2027, age=21, zip3=prefix, tobacco=tobacco
            )
        ]

    assert rates("995") == [101] and rates("996") == [502]
    assert not rates("997") and not rates("995", True)
    for prefix in [None, 995, "99", "99500"]:
        with pytest.raises(ValueError):
            rates(prefix)


def test_zip_and_preliminary_scope(tmp_path):
    folder = tmp_path / "CA"
    folder.mkdir()
    path = folder / "individual.parquet"
    with duckdb.connect() as d:
        d.execute(
            """copy (select 'CA' as state,2027 as "year",'06037' as county,'p' as plan_id,null as standard_terms,
        '21' as age_band, null::integer as tobacco_monthly_cents,* from (values (['90001'],101),(['91001'],502)) t(zips,monthly_cents)) to ? (format parquet)""",
            [str(path)],
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "requires_zip5": True,
                "preliminary": True,
                "limitations": "Test only",
                "individual": {"CA": hashlib.sha256(path.read_bytes()).hexdigest()},
            }
        )
    )

    def lookup(z):
        return list(
            Dataset(folder).individual_premiums(
                county="06037", year=2027, age=21, zip5=z
            )
        )

    assert lookup("90001")[0]["gross_cents"] == 101
    item = lookup("91001")[0]
    assert (
        item["gross_cents"] == 502
        and item["preliminary"]
        and item["schedule_limitations"] == "Test only"
    )
    assert not lookup("90002")
    for z in [None, "999", 90001]:
        with pytest.raises(ValueError):
            lookup(z)


def test_schedule_supersession(monkeypatch, tmp_path):
    from scripts import marketplace_premium_libraries as library

    single = ("PA", "42001", "plan", "digest", "source")
    second = ("PA", "42003", "plan", "digest", "source")
    original = tmp_path / "original"
    combined = tmp_path / "combined"
    monkeypatch.setattr(
        library, "verified", lambda p: [single] if p == original else [single, second]
    )
    assert library.additions([str(original)], [combined]) == [str(combined)]
    with pytest.raises(ValueError, match="Partial overlap"):
        library.additions([str(combined)], [original])

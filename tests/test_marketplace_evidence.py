import json
from decimal import Decimal

import duckdb
import pytest

from benefitpredict.dataset import Dataset
from scripts.marketplace_hospital_counties import resolve
from scripts.marketplace_outpatient import rates, same_street
from scripts.marketplace_panels import panel_ids
from scripts.national_release import hashfile


def test_panel_integrity():
    row = b'{"provider_group_id":9,"network_name":["panel"],"provider_groups":['
    end = b'"in_network":['
    assert panel_ids([row, end], "panel") == {9}
    for lines in (
        [row],
        [row, row, end],
        [end],
        [row.replace(b"panel", b"panel2"), end],
    ):
        with pytest.raises(ValueError):
            panel_ids(lines, "panel")


def test_county_requires_unique_hospital():
    assert same_street("123 North Main Street", "123 N Main St")
    assert not same_street("123 North Main Street", "123 S Main St")
    key = ("WA", "98101", "SEATTLE", "123NMAINST")
    sites = {key: {("53033", "1")}}
    assert resolve(sites, "WA", "98101", "Seattle", "123 N Main St") == ("53033", "1")
    sites[key].add(("53033", "2"))
    assert resolve(sites, "WA", "98101", "Seattle", "123 N Main St") is None


def test_disallow_mixed_institutional_terms():
    with duckdb.connect() as db:
        db.execute("""create table terms as select i rate_group_id,'institutional' billing_class,
        'negotiated' negotiated_type,'ffs' negotiation_arrangement,'outpatient' setting,
        '22' service_codes,'' modifiers,145.12 negotiated_rate,'2027-12-31' expiration_date,
        (10000+i)::varchar billing_code,'CPT' billing_code_type from range(10) t(i);
        create table refs as select rate_group_id,rate_group_id provider_group_id from terms;
        create table people as select provider_group_id,'123' tin,'123' npi,if(provider_group_id=9,'ein','npi') tin_type from refs;
        create table hospitals as select '123' npi""")
        for i, field in enumerate(
            [
                "negotiated_type='percentage'",
                "negotiated_type='per diem'",
                "setting='both'",
                "modifiers='26'",
                "expiration_date='2026-12-24'",
                "expiration_date='2027-02-31'",
                "service_codes='21'",
                "negotiated_rate=140",
            ],
            1,
        ):
            db.execute(
                f"insert into terms select * replace ({field.split('=')[1]} as {field.split('=')[0]}) from terms where rate_group_id=?",
                [i],
            )
        rates(db)
        assert db.execute("select rate_group_id,cents from units").fetchall() == [
            (0, 14512)
        ]


def test_reader_separates_plan_county_year_and_checks_bytes(tmp_path):
    folder = tmp_path / "TX"
    folder.mkdir()
    file = folder / "participation.parquet"
    with duckdb.connect() as db:
        db.execute(
            """copy (select 'TX' state,'48201' county,2027 as "year",'P1' plan_id,'31231' code,
            14512 cents,'A' provider,'B' city,'negotiated' basis,'hospital' as "role",'sha' source_sha,
            'product' disclosure_level) to ? (format parquet)""",
            [str(file)],
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps({"states": {"TX": {"sha256": hashfile(file)}}})
    )
    reader = Dataset(folder).corroborated_prices
    args = {"code": "31231", "county": "48201", "plan_id": "P1", "year": 2027}
    (row,) = reader(**args)
    assert row["usd"] == Decimal("145.12") and row["disclosure_level"] == "product"
    for change in [{"plan_id": "P2"}, {"county": "48203"}, {"year": 2026}]:
        assert not list(reader(**(args | change)))
    for change in [{"year": None}, {"county": "TX"}, {"plan_id": " "}]:
        with pytest.raises(ValueError):
            list(reader(**(args | change)))
    file.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        list(reader(**args))

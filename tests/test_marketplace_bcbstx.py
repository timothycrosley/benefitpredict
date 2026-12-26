import json

import duckdb
import pytest

from scripts.marketplace_bcbstx import parse_line, rows
from scripts.marketplace_bcbstx_hospitals import hospital_roles, match_rates
from scripts.marketplace_bcbstx_verify import terms
from scripts.national_release import hashfile


def directory_line(date="2026-12-07"):
    current = {
        "plan_id": "33602TX0460001",
        "plan_id_type": "HIOS-PLAN-ID",
        "network_tier": "BLUE-ADVANTAGE-HMO",
        "years": [2027],
    }
    old = dict(current, plan_id="33602TX0460002", years=[2026])
    data = {
        "npi": "1000000001",
        "type": "INDIVIDUAL",
        "plans": [current, old],
        "last_updated_on": date,
        "addresses": [
            {"state": "TX", "city": "Austin", "address": "1 SAMPLE ST", "zip": "78701"}
        ],
    }
    return json.dumps(data, separators=(",", ":")).encode()


def test_panel_cache_cannot_leak_across_networks():
    row = directory_line()
    assert parse_line(row, "BAV", "INDIVIDUAL")[0] == {"33602TX0460001"}
    with pytest.raises(ValueError, match="Mixed tiers"):
        parse_line(row, "BFT", "INDIVIDUAL")
    with pytest.raises(ValueError, match="Wrong provider type"):
        parse_line(row, "BAV", "FACILITY")


def test_directory_requires_every_plan_every_row(tmp_path):
    path = tmp_path / "clinicians"
    path.write_bytes(
        b"[\n" + directory_line() + b"\n,\n" + directory_line("2024-01-01") + b"\n]\n"
    )
    assert (
        len(list(rows(path, hashfile(path), "BAV", "INDIVIDUAL", {"33602TX0460001"})))
        == 1
    )
    with pytest.raises(ValueError, match="Incomplete plan set"):
        list(rows(path, hashfile(path), "BAV", "INDIVIDUAL", {"33602TX0460002"}))
    with pytest.raises(ValueError, match="Directory drift"):
        list(rows(path, "bad", "BAV", "INDIVIDUAL", {"33602TX0460001"}))


@pytest.fixture
def db():
    with duckdb.connect() as d:
        d.execute("""create table rates as select i rate_group_id,'99213' billing_code,'CPT' billing_code_type,
            'professional' billing_class,'negotiated' negotiated_type,'ffs' negotiation_arrangement,
            'outpatient' setting,'' modifiers,'11' service_codes,56.0::double negotiated_rate,
            '2027-01-01' expiration_date from range(9) t(i)""")
        d.execute("""create table held as select 1 rate_group_id;
            update rates set setting='inpatient' where rate_group_id=2;
            update rates set expiration_date='2026-12-31' where rate_group_id=3;
            update rates set negotiated_type='percentage' where rate_group_id=4;
            update rates set modifiers='26' where rate_group_id=5;
            update rates set negotiation_arrangement='bundle' where rate_group_id=6;
            update rates set negotiated_rate=56.003 where rate_group_id=7;
            insert into rates from rates where rate_group_id=8""")
        yield d


def test_professional_requires_matching_setting_single_group_and_amount(db):
    terms(db)
    assert db.execute(
        "select rate_group_id,cents from applicable where role='primary'"
    ).fetchall() == [(0, 5600)]


def test_institutional_rejects_unrelated_billing_names_and_conflicts(db):
    db.execute("""update rates set billing_code='64721',billing_class='institutional',service_codes='';
        create table rules(code varchar,role varchar);
        create table sites as select '1000000001' npi,'General Hospital, LLC' organization,'123456' ccn;
        create table providers as select 1 provider_group_id,'1000000001' npi,'ein' tin_type,'12-3456789' tin,'Other' business_name;
        create table rate_providers as select rate_group_id,1 provider_group_id from rates""")
    db.executemany("insert into rules values(?,?)", list(hospital_roles()))
    match_rates(db)
    assert db.execute("from matched").fetchall() == []
    db.execute("update providers set business_name='GENERAL HOSPITAL LLC'")
    match_rates(db)
    assert db.execute("select rate_group_id,cents from matched").fetchall() == [
        (0, 5600)
    ]
    db.execute("update rates set negotiated_rate=57.0 where rate_group_id=7")
    match_rates(db)
    assert db.execute("from matched").fetchall() == []

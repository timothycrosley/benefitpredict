"""Synthetic alternative-disclosure checks, no access to retained or remote data."""

import duckdb
import pytest

from scripts.marketplace_nh_competing import compare


@pytest.fixture
def db():
    with duckdb.connect(config={"threads": 1}) as con:
        con.execute("""create table base as select 1 id, 'p' plan_id, '33011' county, '31231' code,
          'clinic' provider,'M' city,'ent' role,'' modifier,'a' source_sha, 'professional' billing_class,
          'outpatient' setting,'fee schedule' basis, 1000 cents,date '2026-12-01' snapshot""")
        con.execute("""create table targets as select *, '01' npi,'02' billing_npi, 7 provider_group_id,
          null::bigint rate_id,['11'] allowed_pos from base""")
        con.execute("""create table people as select 'a' part,7 provider_group_id,'01' npi,'02' tin,'npi' tin_type,'' business_name
          union all select 'b',7,'01','02','npi','Second'""")
        con.execute("""create table terms as select part,provider_group_id, 8 rate_group_id,'31231' billing_code,
          'CPT' billing_code_type,'professional' billing_class,'fee schedule' negotiated_type,
          (case when part='a' then 10 else 15 end)::double negotiated_rate,'' modifiers,'both' setting,
          'ffs' negotiation_arrangement,'9999-12-31' expiration_date,'11,22' service_codes from people""")
        yield con


@pytest.mark.parametrize(
    ("change", "decision"),
    [
        ("setting='outpatient'", "hold"),
        ("billing_code_type='HCPCS'", "hold"),
        ("negotiated_type='percentage'", "hold"),
        ("negotiation_arrangement='bundle'", "hold"),
        ("expiration_date='2026-12-31'", "hold"),
        ("expiration_date='2026-11-30'", "expired before snapshot"),
        ("modifiers='26'", "different modifier"),
        ("setting='inpatient'", "different setting"),
        ("billing_class='institutional'", "different class"),
        ("service_codes='22'", "different POS"),
        ("service_codes=''", "hold"),
        ("negotiated_rate=10", "same amount"),
    ],
)
def test_cross_part(db, change, decision):
    db.execute(f"update terms set {change} where part='b'")
    report = compare(db)
    assert db.execute("select decision from reviewed where part='b'").fetchone() == (
        decision,
    )
    assert bool(report["held"]) == (decision == "hold")


def test_institutional_other_group(db):
    for table in ["base", "targets", "terms"]:
        db.execute(
            f"update {table} set billing_class='institutional',setting='outpatient'"
        )
    db.execute("update targets set allowed_pos=['22'],rate_id=8,billing_npi=npi")
    db.execute("update people set tin=npi")
    for table in ["people", "terms"]:
        db.execute(f"update {table} set part='a',provider_group_id=18 where part='b'")
    db.execute("update terms set service_codes='22'")
    assert compare(db)["held"] == [("institutional", "fee schedule", 1, 1)]


def test_distinct_billing(db):
    db.execute("update people set tin='03' where part='b'")
    assert not compare(db)["held"]


def test_missing_anchor_cannot_borrow_other_part(db):
    db.execute("delete from terms where part='a'")
    db.execute("update terms set negotiated_rate=10")
    with pytest.raises(ValueError, match="Missing NH price anchor"):
        compare(db)

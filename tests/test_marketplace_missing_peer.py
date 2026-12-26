"""Unknown contract fields must neither erase peers nor create a positive witness."""

import duckdb
import pytest

from scripts.marketplace_rate_overlap import screen

ACTIVE = "9999-12-31"


@pytest.fixture
def panel():
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        d.execute("""
        create table evidence as select 'p' plan_id, '01234' county, 1 provider_id,
          '99213' code, '11' service_codes, 7000 cents, 'primary' as role;
        create table identities as select '01234' county,1 provider_id,'n' npi,
          't123456789' org,'practice' provider,'city' city;
        create table labels as select unnest([1,2]) provider_group_id;
        create table providers as select *, 'n' npi,'123456789' tin,'ein' tin_type from labels;
        create table rate_providers as select *, provider_group_id rate_group_id from labels;
        create table rates as select 1 rate_group_id,'99213' billing_code,70 negotiated_rate,
          '11' service_codes,'professional' billing_class,'negotiated' negotiated_type,
          'ffs' negotiation_arrangement,'outpatient' setting,'' modifiers,
          'CPT' billing_code_type,'9999-12-31' expiration_date;
        """)
        yield d


def peer(d, amount, expiry, modifier, setting, pos="11"):
    d.execute(
        """insert into rates select * replace(2 as rate_group_id,? as negotiated_rate,
        ? as expiration_date, ? as modifiers, ? as setting, ? as service_codes)
        from rates where rate_group_id=1""",
        [amount, expiry, modifier, setting, pos],
    )


def decision(d):
    screen(d)
    return d.execute(
        "select amounts,unknown_amounts,agrees,displayable from place_decisions"
    ).fetchall()


@pytest.mark.parametrize(
    "expiry,modifier,setting",
    [
        (None, "", "outpatient"),
        ("", "", "outpatient"),
        ("unknown", "", "outpatient"),
        ("2027-02-30", "", "both"),
        (ACTIVE, None, "outpatient"),
        (ACTIVE, "", None),
        (ACTIVE, "", ""),
        (ACTIVE, "", "unknown"),
        (None, None, None),
    ],
)
def test_unknown_peer_needs_matching_explicit_witness(panel, expiry, modifier, setting):
    peer(panel, 100, expiry, modifier, setting)
    assert decision(panel) == [([70], [100], False, False)]
    panel.execute("update rates set negotiated_rate=70 where rate_group_id=2")
    assert decision(panel) == [([70], [70], True, True)]
    panel.execute("delete from rates where rate_group_id=1")
    assert decision(panel) == [(None, [70], False, False)]


@pytest.mark.parametrize(
    "expiry,modifier,setting,pos",
    [
        ("2026-12-31", "", "outpatient", "11"),
        ("12/31/2026", None, None, "11"),
        (ACTIVE, "25", "both", "11"),
        (None, "AT", None, "11"),
        (ACTIVE, "", "inpatient", "11"),
        (None, None, "inpatient", "11"),
        (None, None, None, "22"),
    ],
)
def test_explicit_exclusion_precedes_unknown_fields(
    panel, expiry, modifier, setting, pos
):
    peer(panel, 100, expiry, modifier, setting, pos)
    assert decision(panel) == [([70], None, True, True)]


@pytest.mark.parametrize("expiry", ["01/01/2027", "2027-01-01"])
def test_january_first_peer_still_competes(panel, expiry):
    peer(panel, 100, expiry, "", "both", "02,11")
    assert decision(panel) == [([70, 100], None, False, False)]

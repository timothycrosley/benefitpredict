"""Conflicts must be evaluated before the candidate price filter."""

import duckdb
import pytest

from scripts.marketplace_rate_overlap import screen


@pytest.mark.parametrize(
    "place,bill,modifier,held",
    [
        ("11", "123456789", "", True),
        (None, "123456789", "", True),
        ("00", "123456789", "", True),
        ("CSTM-00", "123456789", "", True),
        ("", "123456789", "", True),
        ("CSTM-00", "987654321", "", False),
        ("02,11", "123456789", "", True),
        ("22", "123456789", "", False),
        ("11", "987654321", "", False),
        ("11", "123456789", "24", False),
    ],
)
def test_competing_group(place, bill, modifier, held):
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""
            create table evidence as select 'id' plan_id,'12345' county,1 provider_id,
                '99213' code,'11' service_codes,7000 cents,'primary' as role;
            create table identities as select '12345' county,1 provider_id,'n' npi,
                't123456789' org,'clinic' provider,'town' city;
            create table providers(provider_group_id int,npi varchar,tin varchar,tin_type varchar);
            insert into providers values(1,'n','123456789','ein');
            create table labels as select unnest([1,2]) provider_group_id;
            create table rate_providers as select provider_group_id,provider_group_id rate_group_id from labels;
            create table rates as select 1 rate_group_id,'99213' billing_code,70 negotiated_rate,
                '11' service_codes,'professional' billing_class,'negotiated' negotiated_type,'ffs' negotiation_arrangement,
                'outpatient' setting,'' modifiers,'CPT' billing_code_type,'9999-12-31' expiration_date;
            insert into rates select * replace(2 as rate_group_id,'02' as service_codes) from rates;
        """)
        d.execute("insert into providers values(2,'n',?,'ein')", [bill])
        d.execute(
            """insert into rates select * replace(2 as rate_group_id,100 as negotiated_rate,
                   ? as service_codes,? as modifiers) from rates where rate_group_id=1""",
            [place, modifier],
        )
        assert screen(d) == (
            1,
            int(held),
            1,
            int(not held),
            int(not held),
            int(not held),
        )


@pytest.mark.parametrize(
    "source,rival,expected",
    [
        ("11,22", "22", "11"),
        ("11,22", "11", "22"),
        ("22,11,20", "22", "11,20"),
        ("22,11", "11,22", None),
        ("11,22", "20", "11,22"),
        ("11,22", "22,20", "11"),
    ],
)
def test_narrow_place_projection(source, rival, expected):
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute(
            """
        create table evidence as select 'id' plan_id,'12345' county,1 provider_id,
                '99213' code,? service_codes,10000 cents,'primary' as role""",
            [source],
        )
        d.execute("""
        create table identities as select '12345' county,1 provider_id,'n' npi,
                't123456789' org,'clinic' provider,'town' city;
        create table labels as select unnest([1,2]) provider_group_id;
        create table providers as select *, 'n' npi,'123456789' tin,'ein' tin_type from labels;
        create table rate_providers as select provider_group_id,provider_group_id rate_group_id from labels;
        create table rates as select 1 rate_group_id,'99213' billing_code,100 negotiated_rate,
                service_codes,'professional' billing_class,'negotiated' negotiated_type,'ffs' negotiation_arrangement,
                'outpatient' setting,'' modifiers,'CPT' billing_code_type,'9999-12-31' expiration_date from evidence;
        """)
        d.execute(
            "insert into rates select * replace(2 as rate_group_id,120 as negotiated_rate,? as service_codes) from rates",
            [rival],
        )
        screen(d)
        assert d.execute("select cents,service_codes from safe").fetchall() == (
            [(10000, expected)] if expected else []
        )
        assert d.execute("select service_codes from evidence").fetchone() == (source,)
        d.execute(
            "create table prior as select 'id' plan_id,'12345' county,'clinic' provider,'town' city,'primary' as role,code,cents,service_codes,'net' network,'sha' source_sha,'product' disclosure_level from evidence"
        )
        d.execute("create table keepers as from prior limit 0")
        from scripts.marketplace_rate_overlap import project

        project(d, "net", "sha", enforce_role=False)
        assert (
            d.execute("select cents,service_codes from keepers").fetchall()
            == d.execute("select cents,service_codes from safe").fetchall()
        )

        d.execute("delete from keepers")
        project(d, "net", "sha")
        applicable = bool(expected and "11" in expected.split(","))
        assert d.execute("select service_codes from keepers").fetchall() == (
            [(expected,)] if applicable else []
        )
        d.execute("update rates set negotiated_rate=100")
        screen(d)
        assert d.execute("select service_codes from safe").fetchall() == [(source,)]

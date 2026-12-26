import duckdb
import pytest

from scripts.marketplace_floridablue import BASE, products
from scripts.marketplace_floridablue_verify import match, terms


def test_individual_hios_requires_unambiguous_medical_route():
    row = {
        "reporting_plans": [
            {
                "plan_id": "30252FL014",
                "issuer_name": "Florida Blue",
                "plan_id_type": "hios",
                "plan_market_type": "individual",
                "plan_name": "BlueCare",
            }
        ],
        "in_network_files": [
            {"location": BASE + "FloridaBlue_BCR_in-network-rates.json.gz"}
        ],
    }
    index = {
        "last_updated_on": "2026-12-21",
        "reporting_entity_name": "FloridaBlue",
        "reporting_structure": [row],
    }
    assert products(index, "2026-12-21")["BCR"] == {"30252FL014"}
    row["reporting_plans"][0]["plan_market_type"] = "group"
    assert not products(index, "2026-12-21")["BCR"]
    row["reporting_plans"][0]["plan_market_type"] = "individual"
    row["in_network_files"].append({"location": BASE + "other"})
    with pytest.raises(ValueError, match="Ambiguous"):
        products(index, "2026-12-21")


def test_same_plan_same_clinician_same_rate():
    with duckdb.connect(config={"threads": 1}) as d:
        d.execute("""create table rates as select i rate_group_id,'99213' billing_code,'CPT' billing_code_type,
            'professional' billing_class,'negotiated' negotiated_type,'ffs' negotiation_arrangement,
            'both' setting,'' modifiers,'CSTM-00' service_codes,56.0::double negotiated_rate,
            '2027-01-01' expiration_date from range(9) t(i);
          update rates set modifiers='26' where rate_group_id=1;
          update rates set service_codes='CSTM-01' where rate_group_id=2;
          update rates set setting='inpatient' where rate_group_id=3;
          update rates set expiration_date='2026-12-31' where rate_group_id=4;
          update rates set billing_class='institutional' where rate_group_id=5;
          update rates set negotiated_type='percentage' where rate_group_id=6;
          update rates set negotiated_rate=56.001 where rate_group_id=7;
          insert into rates from rates where rate_group_id=8;
          create table rate_providers as select rate_group_id,1 provider_group_id from rates;
          create table providers as select 1 provider_group_id,'1000000001' npi,'ein' tin_type,'12-3456789' tin;
          create table registered as select '1000000001' npi,'1' kind,'FL' state,'12086' county,'Miami' city,'33101' postal,'207R00000X' tax;
          create table identity_map as select 't123456789' org,'12086' county,'Miami' city,1 provider_id;
          create table catalog as select i plan_id,'12086' county,'N' network from range(5) t(i);
          create table directory as select i plan_id,'1000000001' npi,'INDIVIDUAL' kind,'33101' postal,'MIAMI' city,
            date '2026-12-01' as_of,'A' shard,'PREFERRED' tier from range(4) t(i);
          update directory set tier='OTHER' where plan_id=1;
          update directory set postal='33102' where plan_id=2;
          update directory set kind='FACILITY' where plan_id=3;
          create table target as select '12086' county,1 provider_id,'primary' role_name,'99213' code,5600 cents;
          alter table target rename column role_name to role;""")
        terms(d)
        match(d)
        assert d.execute(
            "select plan_id,rate_group_id,cents from supported"
        ).fetchall() == [(0, 0, 5600)]

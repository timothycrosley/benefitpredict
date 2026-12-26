import pytest

from scripts.marketplace_al_plans import (
    ALIAS,
    ENTITY,
    GROUP,
    NETWORK,
    NPI,
    PRODUCTS,
    aliases,
    check_group,
    routes,
)


def test_nppes_exact_kind_npi_and_name():
    rows = [[NPI, ALIAS, "3", day] for day in ["03/11/2021", "03/16/2007"]]
    assert len(aliases(rows)) == 2
    for field, value in enumerate(
        ["9876543210", "SPRINGHILL HOSPITAL", "4", "01/01/2021"]
    ):
        bad = rows[0].copy()
        bad[field] = value
        with pytest.raises(ValueError):
            aliases([bad, rows[1]])


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "npi"},
        {"value": "12345"},
        {"business_name": "SPRINGHILL HOSPITALS, INC"},
    ],
)
def test_billing_alias_requires_singleton_ein(changes):
    member = {
        "npi": [NPI],
        "tin": {"type": "ein", "value": "123456789", "business_name": ALIAS},
    }
    g = {
        "provider_groups": [member],
        "network_name": [NETWORK],
        "provider_group_id": GROUP,
    }
    check_group(g)
    member["npi"].append("9876543210")
    with pytest.raises(ValueError):
        check_group(g)
    member["npi"].pop()
    member["tin"].update(changes)
    with pytest.raises(ValueError):
        check_group(g)


@pytest.mark.parametrize(
    "changes",
    [
        {"plan_id": "69461AL013"},
        {"plan_name": "National-Ancillary-Network"},
        {"plan_market_type": "group"},
        {"plan_id_type": "EIN"},
    ],
)
def test_alabama_local_product_only(changes):
    plans = [
        {
            "plan_id": pid,
            "issuer_name": ENTITY,
            "plan_name": "Alabama-Provider-Network",
            "plan_market_type": "individual",
            "plan_id_type": "HIOS",
        }
        for pid in PRODUCTS
    ]
    index = {
        "reporting_entity_name": ENTITY,
        "reporting_entity_type": "Insurer",
        "last_updated_on": "2027-01-01",
        "version": "2.0.0",
        "reporting_structure": [
            {"reporting_plans": plans, "in_network_files": [{"location": "example"}]}
        ],
    }
    expected = {pid: {"position": 0, "url": "example"} for pid in PRODUCTS}
    assert routes(index, expected) == expected
    plans[0].update(changes)
    with pytest.raises(ValueError):
        routes(index, expected)

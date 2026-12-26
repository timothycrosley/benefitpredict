import pytest

from scripts.marketplace_ny_uhc_review import NETWORK, SITES, billing, directory, price


def test_singletons_distinguish_other_ein_labels():
    groups = [
        {
            "provider_group_id": k,
            "network_name": [NETWORK],
            "provider_groups": [
                {
                    "npi": [n],
                    "tin": {
                        "value": str(200000000 + k),
                        "type": "ein",
                        "business_name": "A",
                    },
                }
            ],
        }
        for k, (n, *_) in SITES.items()
    ]
    groups.append(
        {
            "provider_group_id": 9,
            "network_name": [NETWORK],
            "provider_groups": [
                {
                    "npi": ["123"],
                    "tin": {"value": "200000821", "type": "ein", "business_name": "B"},
                }
            ],
        }
    )
    assert billing(groups)[1] == {6: 0, 260: 0, 821: 1}
    groups[-1]["provider_groups"][0]["npi"] = [SITES[821][0]]
    with pytest.raises(ValueError):
        billing(groups)


def test_terms():
    item = {
        "billing_code": "0470",
        "billing_code_type_version": "2026",
        "negotiation_arrangement": "ffs",
    }
    p = {
        "setting": "inpatient",
        "billing_class": "institutional",
        "negotiated_type": "negotiated",
        "negotiated_rate": 120,
        "expiration_date": "9999-12-31",
        "billing_code_modifier": [],
        "service_code": [],
        "additional_information": "",
    }
    ref = {"provider_references": [821], "negotiated_prices": [p]}
    assert price(item, ref) == 12000
    for key, val in [
        ("setting", "outpatient"),
        ("billing_class", "professional"),
        ("additional_information", "RC"),
        ("service_code", ["22"]),
    ]:
        with pytest.raises(ValueError):
            price(item, {**ref, "negotiated_prices": [{**p, key: val}]})
    assert (
        price(
            item, {**ref, "negotiated_prices": [{**p, "negotiated_type": "per diem"}]}
        )
        is None
    )


def test_service_at_exact_facility():
    rec = {
        "origin": "https://pndslookup.health.ny.gov/",
        "source": "https://pndslookup.health.ny.gov/facility/search_hp?page=1",
        "zip": "11743",
        "county": "Suffolk",
        "location": [
            "UnitedHealthcare of New York Inc. (Click to show the location for this health plan)",
            "HUNTINGTON HOSPITAL",
            "270 PARK AVE",
            "HUNTINGTON, NY 11743",
        ],
        "service": "Hospital Inpatient",
        "reported": "United Healthcare - Individual Marketplace QHP data submitted on Dec 07, 2026",
        "refreshed": "12/17/2026",
    }
    directory(rec, SITES[821], "HUNTINGTON", "270 PARK AVE")
    for key, val in [
        ("service", "Hospital Outpatient"),
        ("zip", "11742"),
        ("reported", "Medicaid"),
    ]:
        with pytest.raises(ValueError):
            directory({**rec, key: val}, SITES[821], "HUNTINGTON", "270 PARK AVE")

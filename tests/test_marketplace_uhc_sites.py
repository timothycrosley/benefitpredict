import pytest

from scripts.marketplace_uhc_sites import (
    LA_PRODUCTS,
    LA_SOURCE,
    exact_address,
    louisiana_plans,
    louisiana_products,
)


def test_directory_preserves_street_and_role():
    site = {
        "county": "22091",
        "state": "LA",
        "cms": {
            "Hospital Type": "Critical Access Hospitals",
            "State": "LA",
            "ZIP Code": "70441",
            "City/Town": "GREENSBURG",
            "Address": "16874 HIGHWAY 43",
        },
        "registry": {
            "organization": "GENERAL HOSPITAL",
            "county": "22091",
            "state": "LA",
            "postal": "70441",
            "city": "GREENSBURG",
        },
        "street": "16874 Highway 43",
        "directory": [
            {
                "types": ["ACUTE CARE HOSPITAL"],
                "name": "General Hospital",
                "addresses": [
                    {
                        "address": s,
                        "address_2": None,
                        "city": "Greensburg",
                        "state": "LA",
                        "zip": "70441",
                    }
                    for s in ("6214 Highway 10", "16874 Highway 43")
                ],
            }
        ],
    }
    assert exact_address(site)["address"] == "16874 Highway 43"
    assert exact_address({**site, "street": "6214 Highway 10"}) is None
    site["cms"]["Hospital Type"] = "Rural Emergency Hospital"
    assert exact_address(site) is None


def test_mixed_market_rejected():
    row = {
        "in_network_files": [{"location": LA_SOURCE}],
        "reporting_plans": [
            {
                "plan_id": pid,
                "plan_name": "Louisiana-Provider-Network",
                "plan_market_type": "individual",
                "plan_id_type": "HIOS",
                "issuer_name": "UnitedHealthcare-Insurance-Company",
            }
            for pid in LA_PRODUCTS
        ],
    }
    louisiana_products(row)
    row["reporting_plans"][1]["plan_market_type"] = "group"
    with pytest.raises(ValueError):
        louisiana_products(row)


def test_single_tier():
    r = {
        "StandardComponentId": "69842LA0250008",
        "PlanId": "69842LA0250008-01",
        "HIOSProductId": "69842LA025",
        "QHPNonQHPTypeId": "Both",
        "NetworkId": "LAN011",
        "ServiceAreaId": "LAS011",
        "MultipleInNetworkTiers": "No",
        "FirstTierUtilization": "100%",
        "SecondTierUtilization": "",
        "IsNewPlan": "New",
    }
    assert louisiana_plans([r]) == {"69842LA0250008": "New"}
    with pytest.raises(ValueError):
        louisiana_plans([r, {**r, "MultipleInNetworkTiers": "Yes"}])

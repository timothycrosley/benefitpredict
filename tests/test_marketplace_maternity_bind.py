import pytest

from scripts.marketplace_maternity_bind import PRODUCTS, reviewed_ids
from scripts.marketplace_maternity_gaps import exact_facility, names


def test_tennessee_directory_and_product_intersection():
    pids = ["69443TN014" + f"{i:04}" for i in range(1, 9)] + [
        "69443TN018" + f"{i:04}" for i in range(1, 6)
    ]
    observed = [*pids, "69443TN0230001", "69443TN0230002"]
    row = {
        "source": "file",
        "plans": observed,
        "exclude": ["69443TN0140042"],
        "directory": [{"plans": [[p, "NON-PREFERRED"] for p in observed]}],
    }
    attrs = [
        {
            "StandardComponentId": p,
            "PlanId": p + "-01",
            "HIOSProductId": p[:10],
            "QHPNonQHPTypeId": "Both",
            "NetworkId": "TNN011",
            "ServiceAreaId": "TNS011",
            "MultipleInNetworkTiers": "No",
            "FirstTierUtilization": "100%",
            "SecondTierUtilization": "",
        }
        for p in observed + row["exclude"]
    ]
    structure = {
        "in_network_files": [{"location": "file"}],
        "reporting_plans": [
            {
                "plan_id": product,
                "plan_market_type": "individual",
                "plan_id_type": "HIOS",
                "plan_name": "Tennessee-Provider-Network",
                "issuer_name": "UnitedHealthcare-Insurance-Company",
            }
            for product in PRODUCTS
        ],
    }
    assert reviewed_ids(row, structure, attrs) == pids
    attrs[0]["MultipleInNetworkTiers"] = "Yes"
    with pytest.raises(ValueError):
        reviewed_ids(row, structure, attrs)
    attrs[0]["MultipleInNetworkTiers"] = "No"
    structure["reporting_plans"][0]["plan_market_type"] = "group"
    with pytest.raises(ValueError):
        reviewed_ids(row, structure, attrs)


def test_campus():
    enrollment = {
        "ORGANIZATION NAME": "Org",
        "DOING BUSINESS AS NAME": "Community Hospital",
        "ADDRESS LINE 1": "300 MED TECH PARKWAY",
        "CITY": "JOHNSON CITY",
        "STATE": "TN",
        "ZIP CODE": "376042277",
    }
    facility = {
        "name": "Community Hospital",
        "addresses": [["300 Med Tech Pkwy", None, "Johnson City", "TN", "37604"]],
        "types": ["ACUTE CARE HOSPITAL"],
        "date": "2026-12-15",
    }
    assert exact_facility([facility], enrollment)
    assert not exact_facility([facility, facility], enrollment)
    facility["addresses"].append(["123 Main St", None, "Johnson City", "TN", "37604"])
    assert not exact_facility([facility], enrollment)


def test_suffix_is_never_exact():
    row = {
        "organization": "Hospital LLC",
        "business_name": "Hospital",
        "exact_name": False,
    }
    assert names(row, []) == "suffix"
    assert names(row, [("Hospital", "3", "2026-01-01")]) == "alias"

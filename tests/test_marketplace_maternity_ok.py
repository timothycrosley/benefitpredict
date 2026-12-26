import pytest

from scripts.marketplace_maternity_ok import PRODUCTS, check_scope, check_survey


def test_exact_survey():
    text = "Bailey Medical Center 10502 N. 110th East Ave Owasso, Oklahoma 74055 Survey Submission Date: June 26, 2026. 896 live births (i.e., liveborn infants) at this hospital location. The rate of Cesarean sections is 22.7%"
    check_survey(text)
    for token in ("10502", "at this hospital location", "2026", "22.7%"):
        with pytest.raises(ValueError):
            check_survey(text.replace(token, ""))


def test_bailey_sole_tier():
    pids = ["45480OK005" + f"{i:04}" for i in range(1, 10)] + [
        "45480OK011" + f"{i:04}" for i in range(1, 7)
    ]
    row = {
        "source": "file",
        "plans": pids,
        "exclude": [],
        "directory": [{"plans": [[p, "NON-PREFERRED"] for p in pids]}],
    }
    attrs = [
        {
            "StandardComponentId": p,
            "PlanId": p + "-01",
            "HIOSProductId": p[:10],
            "QHPNonQHPTypeId": "Both",
            "NetworkId": "OKN011",
            "ServiceAreaId": "OKS011",
            "MultipleInNetworkTiers": "No",
            "FirstTierUtilization": "100%",
            "SecondTierUtilization": "",
        }
        for p in pids
    ]
    structure = {
        "in_network_files": [{"location": "file"}],
        "reporting_plans": [
            {
                "plan_id": product,
                "plan_market_type": "individual",
                "plan_id_type": "HIOS",
                "plan_name": "Oklahoma-Provider-Network",
                "issuer_name": "UnitedHealthcare-of-Oklahoma-Inc",
            }
            for product in PRODUCTS
        ],
    }
    assert check_scope(row, structure, attrs) == pids
    with pytest.raises(ValueError):
        check_scope(row, structure, attrs[:-1])
    row["directory"][0]["plans"][0][1] = "PREFERRED"
    with pytest.raises(ValueError):
        check_scope(row, structure, attrs)
    row["directory"][0]["plans"][0][1] = "NON-PREFERRED"
    structure["reporting_plans"][0]["plan_market_type"] = "group"
    with pytest.raises(ValueError):
        check_scope(row, structure, attrs)

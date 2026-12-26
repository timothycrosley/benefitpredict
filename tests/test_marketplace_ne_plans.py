import pytest

from scripts.marketplace_ne_plans import (
    DATE,
    NEW,
    TIER,
    check_directory,
    continuity,
    matched,
)


def test_continuity_rejects_issuer_only_or_puf_only_renewal():
    ids = [f"73102NE008{i:04}" for i in range(1, 15)] + [NEW]
    marketed = [
        {
            "plan_id": pid,
            "plan_id_type": "HIOS-PLAN-ID",
            "network": [{"network_tier": TIER}],
            "marketing_name": "issuer",
            "years": [year],
        }
        for pid in ids
        for year in (2026, 2027)
        if pid != NEW or year == 2027
    ]
    rows = [
        {
            "PlanId": pid + "-01",
            "StandardComponentId": pid,
            "HIOSProductId": pid[:10],
            "QHPNonQHPTypeId": "Both",
            "NetworkId": "A",
            "ServiceAreaId": "B",
            "PlanMarketingName": "CMS",
            "IsNewPlan": "New" if pid == NEW else "Existing",
        }
        for pid in ids
    ]
    plans = continuity(marketed, rows)
    assert not plans[NEW]["prior"] and plans[ids[0]]["prior"]
    with pytest.raises(ValueError, match="prior status"):
        continuity(marketed[1:], rows)
    rows[-1]["IsNewPlan"] = "Existing"
    with pytest.raises(ValueError, match="prior status"):
        continuity(marketed, rows)


@pytest.mark.parametrize(
    "changes",
    [
        {"years": [2026]},
        {"years": [2026, 2027]},
        {"network_tier": "OTHER"},
        {"plan_id_type": "HIOS-PRODUCT-ID"},
        {"plan_id": NEW[:-1] + "5"},
    ],
)
def test_exact_year_and_tier(changes):
    row = {
        "years": [2027],
        "plan_id": NEW,
        "plan_id_type": "HIOS-PLAN-ID",
        "network_tier": TIER,
    }
    plans = {NEW: {"prior": False}}
    check_directory({"plans": [row]}, plans)
    with pytest.raises(ValueError):
        check_directory({"plans": [{**row, **changes}]}, plans)


@pytest.mark.parametrize(
    "changes",
    [
        {"address": "8320 Dodge Street"},
        {"city": "Elkhorn"},
        {"state": "IA"},
        {"zip": "68113"},
    ],
)
def test_street_alias_same_site_only(changes):
    site = {
        "npi": "1",
        "postal": "68114",
        "city": "OMAHA",
        "street": "8303 DODGE STREET",
    }
    address = {
        "zip": "68114",
        "address": "8303 Dodge St",
        "city": "Omaha",
        "state": "NE",
    }
    row = {
        "addresses": [address],
        "type": "FACILITY",
        "npi": "1",
        "last_updated_on": DATE,
        "facility_type": ["ACUTE CARE HOSPITAL"],
    }
    assert matched(row, site)
    address.update(changes)
    assert not matched(row, site)

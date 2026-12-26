import pytest

from scripts import marketplace_va_remaining as va
from tests.test_marketplace_il_areas import ledger


def example():
    plan = {
        "issuer": "24251",
        "hios_id": "24251VA0060019",
        "exchange": "Both",
        "published": "Yes",
        "plan_type": "HMO",
        "effective": "2027-01-01",
        "expiration": "2027-12-31",
        "network": "VAN011",
        "service_area": "VAS011",
    }
    return plan, dict(plan, county="51001", rating_area="10", partial="0", zips="")


def test_only_complete_matching_scopes():
    plan, row = example()
    whole = {"51001"}
    assert va.eligible(plan, row, whole)
    assert not va.eligible(plan, row, set())
    for change in (
        {"exchange": "Off"},
        {"published": "No"},
        {"expiration": "2026-12-31"},
        {"plan_type": "PPO"},
    ):
        assert not va.eligible(plan | change, row, whole)
    for change in (
        {"network": "VAN001"},
        {"service_area": "VAS003"},
        {"issuer": "20507"},
        {"partial": "1"},
        {"zips": "22222"},
        {"rating_area": "9"},
    ):
        assert not va.eligible(plan, row | change, whole)


def test_hold_tiered_subset_and_conflicting_guide():
    plan, row = example()
    for change in (
        {"issuer": "88380", "network": "VAN002", "service_area": "VAS004"},
        {
            "issuer": "95185",
            "network": "VAN001",
            "service_area": "VAS002",
            "hios_id": "95185VA0530001",
        },
    ):
        assert not va.eligible(plan | change, row | change, {"51001"})


def test_listing_only_and_fail_on_drift():
    db = ledger()
    va.apply(db)
    r = {
        "carrier": "Insurer",
        "issuer_source": {"url": "https://example.org", "sha256": "abc"},
        "name": "Gold",
        "metal": "Gold",
        "filing": "F",
        "preliminary_sha": "xyz",
    }
    key = ("24251VA0060019", "51001")
    for _ in range(2):
        va.merge(db, {key: r}, {"51001": 1})
    assert db.execute(
        "select services,negotiated,scoped,network from offering"
    ).fetchall() == [(0, 0, 0, None)]
    assert db.execute(
        "select premium_ready,standard_benefits,zip_status from official_supply"
    ).fetchall() == [(0, 0, "unverified")]
    assert db.execute("select count(*) from contribution").fetchone() == (1,)
    with pytest.raises(ValueError):
        va.merge(db, {key: r | {"name": "Changed"}}, {"51001": 1})

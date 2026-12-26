import pytest

from scripts.marketplace_ga_individual import AGES, browser, rates, services

PID = "70893GA0030076"


def test_covered_zip_only():
    area = {
        "MarketCoverage": "Individual",
        "DentalOnlyPlan": "No",
        "IssuerId": "70893",
        "ServiceAreaId": "GAS003",
        "CoverEntireState": "No",
        "PartialCounty": "Yes",
        "County": "13121",
        "ZipCodes": "30309,30306",
    }
    counties = ["13121", "13001"]
    assert services([area], counties)[("70893", "GAS003")] == {
        "13121": ["30306", "30309"]
    }
    for bad in [
        {"County": "13123"},
        {"PartialCounty": "No"},
        {"ZipCodes": ""},
        {"ZipCodes": "3030"},
    ]:
        with pytest.raises(ValueError):
            services([{**area, **bad}], counties)
    with pytest.raises(ValueError, match="overlapping"):
        services([area, area], counties)


def test_ga_independent_tobacco_bands():
    rows = [
        {
            "PlanId": PID,
            "RatingAreaId": "Rating Area 14",
            "IssuerId": "70893",
            "RateEffectiveDate": "2027-01-01",
            "RateExpirationDate": "2027-12-31",
            "Tobaco": "Tobacco User/Non-Tobacco User",
            "Age": age.replace("64+", "64 and over"),
            "IndividualRate": "123.45",
            "IndividualTobaccoRate": "160.21",
        }
        for age in AGES
    ]
    assert rates(rows, {PID})[PID, "14"] == ([12345] * 51, [16021] * 51)
    for bad in [
        rows[:-1],
        rows + [rows[0]],
        [{**rows[0], "RateExpirationDate": "2026-12-31"}],
        [{**rows[0], "IndividualTobaccoRate": "110.00"}],
    ]:
        with pytest.raises(ValueError):
            rates(bad, {PID})


def test_ga_scope_notice():
    html = browser({}, {})
    assert "Georgia Access 2027 Rate PUF" in html
    assert "CMS 2027 Rate PUF" not in html
    assert "Listings with ZIP limits" in html and "Restricted eligibility" in html

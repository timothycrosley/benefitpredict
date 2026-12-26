import pytest

from scripts.marketplace_ny_individual import comparison, tiers


def test_group_only_equal_dependents():
    assert tiers([100, 201, 171, 171, 171, 285, 285, 285]) == [100, 201, 171, 285]


@pytest.mark.parametrize(
    "values",
    [
        [100, 200, 175, 171, 171, 285, 285, 285],
        [100, 200, 171, 171, 171, 285, 285, 286],
        [100] * 7,
        [0] * 8,
    ],
)
def test_invalid_household(values):
    with pytest.raises(ValueError):
        tiers(values)


def test_disclosures():
    row = {
        "county": "36001",
        "plan_id": "p",
        "dependent_limit": 26,
        "county_name": "Albany",
        "name": "Example",
        "metal": "Silver",
        "carrier": "Example",
        "prices": [10, 20, 17, 28],
        "area": "1",
        "source_url": "https://example.com",
        "geography": "manual",
        "federal_area_conflict": True,
        "exhibit_rate_conflict": True,
    }
    text = comparison([row])
    assert (
        "Exhibit 23 rate conflict" in text
        and "Federal service area conflict" in text
        and "Dependent age limit 26" in text
    )
    assert "Age band" not in text and "New Mexico" not in text

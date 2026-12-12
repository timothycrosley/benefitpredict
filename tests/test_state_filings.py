import json

import pytest

from benefitpredict.regions.wa.king.filings import marketplace_filings
from benefitpredict.regions.wa.state_filings import COUNTIES, ISSUERS, OUTPUT, parse_schedule, schedule_urls


def sample(status="Both inside and outside the exchange"):
    rows = {2: "Kitsap and Lewis", 5: "Mason, Pierce, and Thurston", 9: "Walla Walla"}
    areas = "\n".join(f"  {i}  " + (f"Yes  {rows[i]}" if i in rows else "N/A") for i in range(1, 10))
    prices = []
    for age in ["0-14", *range(15, 64), "64 and over"]:
        prices.append(f"  {age}      250.00   500.01    1,090.00   250.00   500.01    1,090.00")
    return f"""Plan Name: Example Gold
  HIOS Plan ID: 80473WA0540001
  Effective Date: 1/1/2027
  Exchange Status: {status}
  Metal Level: Gold
  Plan Type: Non-Standardized Plan
{areas}
""" + "\n".join(prices)


def test_geography_handles_sparse_columns_and_partial_counties():
    plans = parse_schedule(sample(), "sample.pdf")
    assert set(plans) == {"Kitsap", "Lewis", "Mason", "Pierce", "Thurston", "Walla Walla"}
    assert plans["Kitsap"][0]["premiums"] == [250.0] * 51
    assert plans["Pierce"][0]["premiums"] == [500.01] * 51
    assert plans["Walla Walla"][0]["premiums"] == [1090.0] * 51
    assert plans["Lewis"][0]["standard"] is False
    assert parse_schedule(sample("Outside the Exchange"), "sample.pdf") == {}


@pytest.mark.parametrize(("old", "new"), [
    ("Kitsap", "Clark"),
    ("1/1/2027", "1/1/2026"),
    ("250.00", "258.32"),
    ("1,090.00", ""),
    ("64 and over", "63"),
    ("Both inside and outside the exchange", "Unknown status"),
])
def test_unexpected_layout_or_values_fail_closed(old, new):
    with pytest.raises(ValueError):
        parse_schedule(sample().replace(old, new, 1), "sample.pdf")


def test_missing_source_stops_refresh():
    with pytest.raises(ValueError):
        schedule_urls("<h2>2027 plans</h2><table></table>")


def test_statewide_snapshot_matches_king_and_contains_only_complete_plans():
    data = json.loads(OUTPUT.read_text())
    counties = data["counties"]
    assert data["year"] == 2027
    assert set(counties) == set(COUNTIES) and len(counties) == 39
    assert sum(map(len, counties.values())) == 1194
    unique = {}
    rates = {}
    for county, plans in counties.items():
        assert len({plan["id"] for plan in plans}) == len(plans) > 0
        for plan in plans:
            plan_id = plan["id"]
            assert ISSUERS[plan_id[:5]] == plan["carrier"]
            assert plan["source"].startswith("https://www.insurance.wa.gov/sites/default/files/")
            assert len(plan["premiums"]) == 51 and min(plan["premiums"]) > 0
            key = (plan_id, COUNTIES[county])
            assert rates.setdefault(key, plan["premiums"]) == plan["premiums"]
            info = {k: v for k, v in plan.items() if k != "premiums"}
            assert unique.setdefault(plan_id, info) == info
    assert len(unique) == 81
    assert [{k: v for k, v in p.items() if k != "source"} for p in counties["King"]] == marketplace_filings()

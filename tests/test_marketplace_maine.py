import pytest

from scripts.marketplace_maine import check_notices, county, withdrew


def test_confirmed_withdrawal_and_conflicting_issuer():
    assert withdrew("33653ME0010008", "33653", "Maine Community Health Options")
    assert not withdrew("96667ME0310173", "96667", "Harvard Pilgrim")
    with pytest.raises(ValueError):
        withdrew("33653ME0010008", "96667", "Harvard Pilgrim")


def test_stale_or_missing_notice():
    text = "no individual health insurance coverage from <b>CHO</b> will be available in 2027"
    second = "removal of Community Health Options (CHO) plans for 2027. no other insurance companies offering Platinum"
    check_notices(text, second)
    with pytest.raises(ValueError):
        check_notices(text.replace("2027", "2026"), second)
    with pytest.raises(ValueError):
        check_notices(text, "")


def test_partial_county_is_held():
    r = {
        "PARTIAL COUNTY": "false",
        "COVER ENTIRE STATE": "false",
        "ZIP CODE": "",
        "COUNTY": "York - 23031",
        "COUNTY NAME": "York",
    }
    index = {"23031": ["York County"]}
    assert county(r, index) == "23031"
    for k, v in [
        ("PARTIAL COUNTY", "true"),
        ("ZIP CODE", "04001"),
        ("COUNTY NAME", "Other"),
    ]:
        with pytest.raises(ValueError):
            county({**r, k: v}, index)

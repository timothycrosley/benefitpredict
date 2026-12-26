from decimal import Decimal

import pytest

from scripts.marketplace_kentucky_ambetter import conditional_limits, schedule


def test_zero_does_not_assume_zero_oop():
    body = "SBC-72001KY0020002-02-2027 01/01/2027 12/31/2027 Test: Zero Cost Sharing Plan Variation Important Questions $0 Not Applicable. This plan does not have an out-of-pocket limit"
    assert conditional_limits("72001KY0020002-02", "Test", body) == {
        "deductible_usd": 0,
        "oop_applicability": "Not Applicable",
    }
    with pytest.raises(ValueError):
        conditional_limits("72001KY0020003-02", "Test", body)


def test_referral_condition_is_required():
    body = "SBC-72001KY0020002-03-2027 01/01/2027 12/31/2027 Test: Limited Cost Sharing Plan Variation Important Questions $0 at Indian Health Care Provider (IHCP) or with IHCP referral at non-IHCP; or $5,000 individual / $10,000 family For network providers: $8,000 individual / $16,000 family"
    terms = conditional_limits("72001KY0020002-03", "Test", body)
    assert terms["ihcp_or_ihcp_referral_deductible_usd"] == 0
    assert terms["other_deductible_usd"] == [5000, 10000]
    with pytest.raises(ValueError):
        conditional_limits(
            "72001KY0020002-03", "Test", body.replace("IHCP referral", "referral")
        )


def test_schedule_keeps_reported_tobacco_precision():
    plan = {"base": Decimal(100), "area_factors": {"1": Decimal(1)}}
    prices = {
        "21": {
            "monthly_cents": "10000",
            "tobacco_monthly_cents": "11501",
            "tobacco_rule": "Tobacco User/Non-Tobacco User",
        }
    }
    assert schedule(plan, "1", {"21": Decimal(1)}, prices) == {"21": [0, 0, 1]}
    with pytest.raises(ValueError):
        schedule(plan, "1", {"21": Decimal(1), "22": Decimal(1)}, prices)

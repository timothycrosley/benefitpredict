import pytest

from scripts.marketplace_maine_zero import CHANNEL, parse, visits

PLAN = "96667ME0310171"
PARENTS = {
    PLAN + "-01": {
        "plan": PLAN,
        "variant": PLAN + "-01",
        "name": "Clear Choice HMO Gold 2000",
    }
}
DOCUMENT = {
    "channel": CHANNEL,
    "name": "HMO CSR 100",
    "kind": "HMO",
    "medical": "MD001",
    "rx": "RX002",
    "vision": "VS003",
}
BODY = """Coverage Period: 01/01/2027 - 12/31/2027
HMO CSR 100 Coverage for: Individual + Family | Plan Type: HMO
What is the overall $0 See the Common Medical Events
deductible? Benefits are administered on a Calendar Year basis
What is the out-of-pocket Not applicable. This plan does not have an out-of-pocket limit on your expenses.
MD001, RX002, VS003
Form No: 3067 _IND_96667ME0310171-02"""


def test_zero_is_not_an_oop_limit():
    r = parse(DOCUMENT, BODY, PARENTS)
    assert r["variant"] == PLAN + "-02"
    assert r["deductible_cents"] == 0
    assert r["oop_cents"] is None and r["oop_status"] == "not_applicable"


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("-02", "-03"),
        ("0171", "0178"),
        ("3067", "3066"),
        ("12/31/2027", "12/31/2026"),
        ("RX002", "RX003"),
        ("$0", "$100"),
        ("Not applicable.", "$0."),
        ("-02", "-02 96667ME0310172-02"),
    ],
)
def test_cross_plan_or_mismatched_terms_held(original, replacement):
    with pytest.raises(ValueError):
        parse(DOCUMENT, BODY.replace(original, replacement), PARENTS)


def test_wrong_channel_held():
    with pytest.raises(ValueError):
        parse({**DOCUMENT, "channel": "Off EXCHANGE with dental"}, BODY, PARENTS)


def test_office_terms_require_unchanged_columns_and_referrals():
    pages = """Do you need a referral to Yes. see a specialist?\fNetwork Provider Out-of-Network Provider
    Primary care visit to treat an No charge; deductible does Not covered None
    provider’s office or clinic injury or illness not apply Specialist visit No charge; deductible does Not covered None
    not apply Preventive care/screening/"""
    assert visits(pages, "HMO", False)["specialist_referral"] is True
    for body in [
        pages.replace("Yes.", "No."),
        pages.replace("Not covered", "Covered"),
        pages.replace("No charge", "$20 copay"),
    ]:
        with pytest.raises(ValueError):
            visits(body, "HMO", False)

import pytest

from scripts.marketplace_co_individual import DATES, ONE, TWO, quote


def sample(issuer, rule, t):
    return [
        issuer + "CO0220053",
        *DATES,
        "40",
        rule,
        "Rating Area 9",
        "401.11",
        t,
        *([""] * 7),
        issuer,
        "Individual",
    ]


def test_explicit_no_preference():
    assert quote(sample("76680", ONE, ""))[1] == (40111, 40111)
    assert quote(sample("55584", TWO, "428"))[1] == (40111, 42800)


@pytest.mark.parametrize(
    "issuer,rule,price",
    [
        ("55584", TWO, ""),
        ("76680", ONE, "402"),
        ("21032", ONE, ""),
        ("97879", TWO, "400"),
        ("55584", ONE, ""),
    ],
)
def test_missing_or_ambiguous_tobacco(issuer, rule, price):
    with pytest.raises(ValueError):
        quote(sample(issuer, rule, price))

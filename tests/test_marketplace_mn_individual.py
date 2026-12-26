import pytest

from scripts.marketplace_mn_individual import DATES, ONE, TWO, check_market, quote


def sample(issuer, rule, t):
    return [
        issuer + "MN0220053",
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
    assert quote(sample("57129", ONE, ""))[1] == (40111, 40111)
    assert quote(sample("31616", TWO, "428"))[1] == (40111, 42800)


@pytest.mark.parametrize(
    "issuer,rule,price",
    [
        ("31616", TWO, ""),
        ("57129", ONE, "402"),
        ("21032", ONE, ""),
        ("70373", TWO, "400"),
        ("31616", ONE, ""),
    ],
)
def test_missing_or_ambiguous_tobacco(issuer, rule, price):
    with pytest.raises(ValueError):
        quote(sample(issuer, rule, price))


def test_market_diagnostics():
    bench = {"adult": 1000, "family": 1150}
    prices = [
        [cost] * 4 + [999] * 22 + [adult]
        for cost, adult in [(200, 1000), (100, 990), (300, 1050)]
    ]
    assert check_market(prices, set(), bench)["household_difference"] == 50
    assert "adult" not in check_market(prices, {"missing"}, bench)
    prices[0][26] = 1010
    with pytest.raises(ValueError):
        check_market(prices, set(), bench)


def test_no_single_price_inference():
    with pytest.raises(ValueError):
        quote(sample("70373", TWO, ""))
    assert quote(sample("70373", TWO, "401.11"))[1] == (40111, 40111)

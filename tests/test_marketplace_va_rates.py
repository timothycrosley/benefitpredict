import pytest

from scripts import marketplace_va_rates as va


def rows():
    return [
        {
            "state": "VA",
            "hios_id": "20507VA1410008",
            "area": "1",
            "age_band": age,
            "monthly_cents": "12000",
            "tobacco_monthly_cents": "",
            "tobacco_rule": "No Preference",
        }
        for age in va.AGES
    ]


def test_tobacco_duplicates_and_incomplete_rates():
    r = rows()
    assert len(va.schedules(r)["20507VA1410008", "1"]) == 51
    for invalid in (
        r[1:],
        r + [r[0]],
        r[1:] + [r[0] | {"tobacco_monthly_cents": "12000"}],
    ):
        with pytest.raises(ValueError):
            va.schedules(invalid)


def test_curve_diagnostics_only():
    factors = [765, 1000, 1278, 3000]
    values = [f * 10 for f in factors]
    assert va.curve_test(values, factors) == "all"
    assert va.curve_test([7650, 10000, 12780, 30005], factors) == "except_64_plus"
    assert va.curve_test([7650, 10005, 12780, 30000], factors) == "except_21_to_24"
    assert va.curve_test([7650, 10005, 12980, 30000], factors) == "unexplained"


def test_area_prices_can_differ_from_county_prices():
    plans = {
        p: {"metal": "Expanded Bronze" if p.startswith("b") else "Silver"}
        for p in ("b1", "b2", "s1", "s2", "s3")
    }
    rates = {(p, "7"): [i] * 51 for i, p in enumerate(plans, 1)}
    assert va.rank(plans.keys(), "7", rates, plans) == [(1, "b1"), (4, "s2")]
    assert va.rank(["b2", "s2", "s3", "s2"], "7", rates, plans) == [
        (2, "b2"),
        (5, "s3"),
    ]

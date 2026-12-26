import pytest

from scripts.marketplace_upmc_individual import BANDS, schedule


def test_separate_tobacco_and_boundaries():
    base = [
        (age, 10000 + i, 10000 + 2 * i, 88 + (i > 30)) for i, age in enumerate(BANDS)
    ]
    r = schedule(base)
    assert r["pages"] == [88, 89]
    assert r["monthly_cents"][-1] == 10050
    assert r["tobacco_monthly_cents"][-1] == 10100
    for bad in [
        base[1:],
        base + [base[-1]],
        base[::-1],
        [("0-14", 10000, 9999, 88), *base[1:]],
        [*base[:-1], ("64 and over", 9000, 10100, 89)],
    ]:
        with pytest.raises(ValueError):
            schedule(bad)

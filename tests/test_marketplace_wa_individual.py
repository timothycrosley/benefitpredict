import pytest

from scripts.marketplace_wa_individual import amounts, browser, parity


def test_wa_individual_cents():
    assert amounts([599.99] * 51) == [59999] * 51
    for rates in [[200] * 50, [0] * 51, [120.001] * 51]:
        with pytest.raises(ValueError, match="age premiums"):
            amounts(rates)


def test_wa_county_comparison_parity():
    p = {
        "id": "12435WA0010001",
        "name": "Filed name",
        "standard": True,
        "metal": "Gold",
        "carrier": "wellpoint",
        "premiums": [599.99] * 51,
    }
    parity([p], [{**p, "name": "Abbreviated title"}])
    for book in [
        [],
        [p, p],
        [{**p, "id": "12435WA0010002"}],
        [{**p, "premiums": [450] * 51}],
        [{**p, "standard": False}],
    ]:
        with pytest.raises(ValueError):
            parity([p], book)


def test_wa_paired_columns_and_caveats():
    html = browser({})
    assert "same amounts for tobacco and non-tobacco" in html
    assert "Restricted eligibility" in html and "on-exchange" in html
    assert "Washington Office of the Insurance Commissioner" in html
    assert "New Mexico" not in html

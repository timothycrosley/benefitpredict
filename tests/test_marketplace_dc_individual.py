import pytest

from scripts.marketplace_dc_individual import browser, schedule


def body(page):
    width = 6 if page == 18 else 7
    cells = " ".join(f"\u0024{i}.00" for i in range(1, width + 1))
    bands = ["0–20", *map(str, range(21, 65)), "65+*" if page == 18 else "65+**"]
    return (
        "2027 Washington, D.C. Rates\nRates are valid January 1–December 31, 2027 only.\n"
        "not eligible for Medicare\nunder the age of 30 or hardship exemption\n"
        + "\n".join(age + " " + cells for age in bands)
    )


def test_dc_page_order():
    bronze = schedule(18, body(18))
    gold = schedule(19, body(19))
    assert bronze["DC27-CF01"] == [300] * 51
    assert bronze["DC27-CF03"] == [100] * 51
    assert gold["DC27-CF07"] == [300] * 51
    assert gold["DC27-CF09"] == [100] * 51
    assert gold["DC27-CF13"] == [700] * 51


def test_dc_no_unsupported_age_extension():
    page = body(19)
    for bad in [
        page.replace("0–20", "0–14"),
        page.replace("65+** $1.00", "65+** $2.00"),
        page.replace("hardship exemption", ""),
        page.replace("$5.00", ""),
    ]:
        with pytest.raises(ValueError):
            schedule(19, bad)


def test_dc_restrictions():
    html = browser({})
    assert "hardship exemption" in html and "Medicare eligibility" in html
    assert "Separate tobacco rates are unavailable" in html

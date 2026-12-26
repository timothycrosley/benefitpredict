import pytest

from scripts.marketplace_md_individual import (
    AGES,
    active,
    bands,
    guide_zips,
    no_surcharge,
    page,
)


def test_approved_bands():
    text = "\n".join(a + " $1,000.02 333.99" for a in AGES)
    assert bands(text, 2) == [[100002] * 51, [33399] * 51]
    for bad in (
        text.replace("63 ", "62 "),
        text.replace("333.99", "0.00"),
        text.split("\n", 1)[1],
        text.replace("333.99", "333"),
    ):
        with pytest.raises(ValueError):
            bands(bad, 2)


def test_approval_selects_only_active_exchange():
    text = """1.4 Plan ID (Standard Component ID) a b c
1.5 Metal Gold Silver Bronze
1.7 Plan Category New Terminated New
1.9 Exchange Plan? Yes Yes No"""
    assert active(text) == {"a": "Gold"}
    with pytest.raises(ValueError):
        active(text.replace("Yes Yes", "Yes"))


def test_tobacco_requires_explicit_memo():
    text = "Wellpoint will not charge a tobacco surcharge for smokers."
    assert no_surcharge("72545", text)
    assert not no_surcharge("72545", text.replace(" not ", " "))
    assert not no_surcharge("90296", text)


def test_guide_holds_complete_marked_ranges():
    allowed, flagged = guide_zips("20693 ZIP codes for Maryland 21757–59† 21762 21787†")
    assert flagged == {"21757", "21758", "21759", "21787"}
    assert allowed - flagged == {"21762"}
    with pytest.raises(ValueError):
        guide_zips("ZIP codes for Maryland 21757–59 21758")


def test_zip_scope_guard():
    row = {
        "county": "24017",
        "county_name": "Charles",
        "area": "2",
        "plan_id": "90296MD0610001",
        "name": "</script>",
        "carrier": "KP",
        "metal": "Silver",
        "filing": "x",
        "source_page": 2,
        "amounts": [500] * 51,
        "zips": ["20601"],
    }
    html = page([row], True)
    assert "r[7].includes(zip.value)" in html and "county.onchange=refresh" in html
    assert html.count("</script>") == 1
    assert 'id="zip"' not in page([{**row, "zips": None}], False)

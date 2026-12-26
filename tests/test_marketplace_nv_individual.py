import json

import pytest

from scripts.marketplace_nv_individual import SOURCE, browser, eligibility, schedule


def test_nevada_age_scope():
    amounts = [10000] * 8 + [30000] * 43
    plan = {"rates": {"1": amounts}, "links": {"Nevada rate search": SOURCE}}
    assert schedule(plan, "1") == amounts
    with pytest.raises(ValueError, match="rating area"):
        schedule(plan, "2")
    for bad in [
        amounts[1:],
        [None] + amounts[1:],
        [0] + amounts[1:],
        amounts[:-1] + [40000],
    ]:
        with pytest.raises(ValueError, match="age schedule"):
            schedule({**plan, "rates": {"1": bad}}, "1")


def test_nevada_service_evidence():
    key = ("32003", "45142NV0100001")
    area = {
        "rating_area": "1",
        "issuer": "45142",
        "partial": "0",
        "year": "2027",
        "zips": "",
    }
    assert eligibility(key[1], key[0], "1", {key: area}) == "DOI and RBIS"
    assert eligibility("41094NV0030064", "32005", "3", {}) == "DOI only"
    with pytest.raises(ValueError, match="Missing federal"):
        eligibility("45142NV0130001", key[0], "1", {key: area})
    for change in [
        {"partial": "1"},
        {"year": "2026"},
        {"rating_area": "4"},
        {"zips": "89101"},
    ]:
        with pytest.raises(ValueError, match="area scope"):
            eligibility(key[1], key[0], "1", {key: {**area, **change}})


def test_nevada_private_browser():
    data = {
        "32003": [
            "Clark County",
            "1",
            [
                [
                    "id",
                    "</script>",
                    "Issuer",
                    "Catastrophic",
                    "1",
                    [100] * 51,
                    None,
                    None,
                    SOURCE,
                ]
            ],
        ]
    }
    html = browser(data)
    assert "New Mexico" not in html and "Restricted eligibility" in html
    assert "non-tobacco rates only" in html and 'id="tobacco"' not in html
    assert html.count("</script>") == 1
    payload = html.split("const [data,details,bands,url]=")[1].split(";\nconst")[0]
    rows, terms, ages, source = json.loads(payload)
    assert rows == data and not terms and source == SOURCE
    assert ages == ["0-14", *map(str, range(15, 64)), "64+"]

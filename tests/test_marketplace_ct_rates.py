import json

import pytest

from scripts.marketplace_ct_rates import AREAS, GROUPS, browser, repeated


def test_identical_household_examples_are_held():
    pages = ["\n".join(f"{name} $500 $600" for name, _ in AREAS.values())] * 94
    assert repeated(pages) == GROUPS
    pages[-1] = pages[-1].replace("$500", "$999")
    with pytest.raises(ValueError, match="changed CT household"):
        repeated(pages)


def test_ct_benchmark_only():
    html = browser(
        [
            {
                "county": "09001",
                "county_name": "Fairfield County",
                "area": "1",
                "monthly_cents": 84371,
                "carrier": "ConnectiCare Benefits, Inc.",
                "name": "Choice Silver Standard POS",
                "metal": "Silver",
            }
        ]
    )
    assert "No other ages" in html and "age.disabled=true" in html
    assert "Lowest gross premium first" not in html
    data, _, bands, source = json.loads(
        html.split("const [data,details,bands,url]=")[1].split(";\nconst")[0]
    )
    assert bands == ["21"] and source.endswith("#page=52")
    assert data["09001"][2][0][5:7] == [[84371], None]

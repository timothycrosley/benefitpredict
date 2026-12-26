from decimal import Decimal

import pytest

from scripts.marketplace_ri_identity import LIMITED, STANDARD, choose, rounded


def inputs():
    return {
        p: {
            "name": "Neighborhood PRIMARY 5500/11000 " + title,
            "serff": "NHRI-134944757",
            "metal": "Silver",
            "base": Decimal(rate),
        }
        for p, title, rate in [
            (LIMITED, "WPD", "491.10"),
            (STANDARD, "WA WPD", "491.83"),
        ]
    }


def test_separate_primary():
    filings = inputs()
    assert rounded(49110) == [491, 628, 1333]
    assert rounded(49183) == [492, 629, 1335]
    for p in [STANDARD, LIMITED]:
        r = filings[p]
        assert (
            choose(
                {
                    **r,
                    "name": "Neighborhood PRIMARY 5500/11000",
                    "whole_dollars": rounded(int(r["base"] * 100)),
                    "hios_id": p,
                },
                filings,
            )
            == p
        )


def test_ambiguous_primary():
    filings = inputs()
    filings[LIMITED]["base"] = filings[STANDARD]["base"]
    with pytest.raises(ValueError):
        choose(
            {**filings[STANDARD], "whole_dollars": rounded(49183), "hios_id": STANDARD},
            filings,
        )


def test_old_variant_does_not_match_chart():
    filings = inputs()
    with pytest.raises(ValueError):
        choose(
            {**filings[LIMITED], "whole_dollars": [492, 629, 1335], "hios_id": LIMITED},
            filings,
        )

from decimal import Decimal

import pytest

from scripts.marketplace_minnesota_rates import ISSUERS, approved, check_change, design


def test_individual_final_section_only():
    heading = "Individual Market Final Average Rate Changes for Plan Year 2027"
    cells = "".join(f"<td>{issuer}</td><td>10.0%</td>" for issuer in ISSUERS.values())
    assert approved(heading + cells + "</table>" + cells)["Blue Plus"] == "10.0%"
    with pytest.raises(ValueError):
        approved(heading.replace("Final", "Proposed") + cells)
    with pytest.raises(ValueError):
        approved(heading + cells.replace("Blue Plus", "Quartz Health Plan MN"))


def test_issuer_averages_round_to_tenth_and_reject_disagreements():
    assert check_change("57129", Decimal("0.1732"), "17.3%") == 1730
    with pytest.raises(ValueError):
        check_change("57129", Decimal("0.1735"), "17.3%")


def test_new_is_not_zero_increase():
    assert check_change("19541", Decimal(0), "New issuer for 2027") is None
    with pytest.raises(ValueError):
        check_change("19541", Decimal(0), "0.0%")


def test_exact_design_with_network():
    cover = {"$3500 Plus Silver", "HealthPartners Easy Compare Gold Rx Copay"}
    assert (
        design("Peak $3,500 Plus Silver", "HealthPartners Peak Network", cover)
        == "$3500 Plus Silver"
    )
    assert (
        design(
            "HealthPartners Easy Compare Gold Rx Copay Alpine",
            "HealthPartners Alpine Network",
            cover,
        )
        == "HealthPartners Easy Compare Gold Rx Copay"
    )
    with pytest.raises(ValueError):
        design("Peak $3,500 Plus Silver", "HealthPartners Cornerstone Network", cover)
    with pytest.raises(ValueError):
        design("Peak $3,500 Silver", "HealthPartners Peak Network", cover)

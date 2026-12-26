import pytest

from scripts.marketplace_illinois_bcbs import (
    BASE,
    BASE_PLAN,
    parse_index,
    parse_sbc,
    share,
)

URL = BASE + "sbc/2027/sbc-shsh30baviilp-il-2027.pdf"


def test_only_on_exchange_and_strict_alignment():
    page = (
        "Blue Precision SilverSM HMO  Off-exchange Plan  Summary of Benefits\nBlue Precision SilverSM HMO  "
        + BASE_PLAN
        + "  Summary of Benefits"
    )
    assert list(parse_index(page, [URL, URL])) == [
        ("Blue Precision Silver HMO", BASE_PLAN, URL)
    ]
    with pytest.raises(ValueError):
        list(parse_index(page, [URL]))


def test_share_basis():
    assert share("40%") == {"coinsurance_percent": 40}
    assert share("$40 copay") == {"copay_cents": 4000}
    assert share("No Charge") == {"copay_cents": 0}
    with pytest.raises(ValueError):
        share("120%")


def test_wrong_variant_rejected_before_reading_amounts():
    text = (
        "Coverage Period: 01/01/2027 – 12/31/2027 Plan Type: HMO Company: Test The Summary "
        + BASE
        + "bb/2027/bb_shsh30baviilp_il_2027.pdf"
    )
    with pytest.raises(ValueError, match="variance"):
        parse_sbc("Test", "On-exchange 87% AV CSR Plan", URL, text)
    with pytest.raises(ValueError, match="title or term"):
        parse_sbc("Test", BASE_PLAN, URL, text.replace("01/01/2027", "01/01/2026"))

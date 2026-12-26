import pytest

from scripts.marketplace_id_individual import browser, cents, verified_alias


def test_id_premium_cent_precision():
    assert cents(436.78999999999996) == 43679
    for v in [0, False, 414.135, "414.13"]:
        with pytest.raises(ValueError, match="Excel precision"):
            cents(v)


def test_id_local_match_requires_county_amount_and_filing():
    p = {
        "id": "local",
        "localId": True,
        "issuer": "Molina Healthcare",
        "name": "Test",
        "metal": "Silver",
    }
    alias = {
        "hios_id": "91278ID0020002",
        "issuer": "Molina Healthcare",
        "metal": "Silver",
        "name": "Test",
        "filing_name": "Test",
        "submission": "A",
        "counties": {"16001": {"doi_age_40_cents": 12345, "rating_area": "3"}},
        "category": "Renewing",
        "cms_2027": None,
    }
    filings = {alias["hios_id"]: {"name": "Test", "metal": "Silver", "submission": "A"}}
    audit = {"plans": {"local": alias}}
    assert verified_alias(p, "16001", "3", 12345, audit, filings) == alias["hios_id"]
    for area, price in [("2", 12345), ("3", 12346)]:
        with pytest.raises(ValueError):
            verified_alias(p, "16001", area, price, audit, filings)
    alias["category"] = "New"
    with pytest.raises(ValueError):
        verified_alias(p, "16001", "3", 12345, audit, filings)


def test_id_explicit_comparison_scope():
    html = browser({})
    assert "Only five St. Luke’s exchange plans" in html
    assert "CMS 2027" not in html

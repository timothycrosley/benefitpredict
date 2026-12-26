import pytest

from scripts.marketplace_minnesota_aspirus import catalog, limits, validate


def test_variant_and_title():
    page = "01/01/2027-12/31/2027\nHMO Bronze 7500 Plan Type: HMO\n19541MN0010011-01"
    validate(page, "19541MN0010011", "HMO Bronze 7500")
    for wrong in (
        page.replace("-01", "-02"),
        page.replace("7500", "7000"),
        page.replace("2027", "2026"),
    ):
        with pytest.raises(ValueError):
            validate(wrong, "19541MN0010011", "HMO Bronze 7500")


def test_catalog_conflicts():
    row = '<td>HMO Bronze 7500</td><td><a href="/aspirus/SBCs/2027/19541MN0010011-01.pdf">19541MN0010011-01</a>'
    heading = "2027 On-Marketplace"
    assert catalog(heading + row) == {"19541MN0010011": "HMO Bronze 7500"}
    for wrong in (
        row,
        heading + row + row,
        heading + row.replace("-01</a>", "-02</a>"),
    ):
        with pytest.raises(ValueError):
            catalog(wrong)


def test_zero_medical_deductible_and_pharmacy_separation():
    assert limits("In-network: $0 individual / $0 family.") == (0, 0)
    assert limits("In-network: $7,000 individual /$14,000 family.") == (7000, 14000)
    with pytest.raises(ValueError):
        limits("Yes, In-network pharmacy: $1,500 individual / $16,600 family.")

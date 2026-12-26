import pytest

from scripts.marketplace_maternity import eligible, verify_maternity


def evidence():
    r = {
        "NPI": "123",
        "CCN": "045",
        "MULTIPLE NPI FLAG": "N",
        "PROVIDER TYPE CODE": "00-09",
        "PRACTICE LOCATION TYPE": "MAIN/PRIMARY HOSPITAL LOCATION",
        "SUBGROUP - ACUTE CARE": "Y",
        "REH CONVERSION FLAG": "N",
        "ADDRESS LINE 1": "123 EAST MAIN STREET",
        "ADDRESS LINE 2": "",
        "STATE": "AL",
        "CITY": "MOBILE",
        "ZIP CODE": "366081234",
    }
    measures = [
        {
            "Measure ID": code,
            "Score": "Yes" if code == "SM_7" else "24",
            "Sample": "50",
            "Facility ID": "045",
            "State": "AL",
            "City/Town": "MOBILE",
            "Address": "123 E MAIN ST",
            "ZIP Code": "36608",
            "Start Date": "01/01/2025",
            "End Date": "12/31/2025",
        }
        for code in ("SM_7", "PC_02", "PC_07a")
    ]
    return r, measures


def test_identity():
    r, m = evidence()
    assert eligible("123", "045", [r], [r], m)
    assert not eligible("123", "045", [r], [dict(r, NPI="999")], m)
    assert not verify_maternity("1003814971", "280040")
    assert not verify_maternity("1013068808", "19Z300")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("MULTIPLE NPI FLAG", "Y"),
        ("PRACTICE LOCATION TYPE", "HOSPITAL SWING-BED UNIT"),
        ("ADDRESS LINE 1", "124 E MAIN ST"),
    ],
)
def test_wrong_campus(key, value):
    r, m = evidence()
    r[key] = value
    assert not eligible("123", "045", [r], [r], m)


def test_delivery_evidence():
    r, m = evidence()
    assert not eligible("123", "045", [r], [r], m + [m[0]])
    assert not eligible("123", "045", [r], [r], m[:2])
    m[0]["Score"] = (
        "Not Applicable (our hospital does not provide inpatient labor/delivery care)"
    )
    assert not eligible("123", "045", [r], [r], m)

import pytest

from scripts import marketplace_anthem_sbc as sbc


def test_distinct_issuer_networks():
    row = {
        "state": "VA",
        "contractCode": "0FUB",
        "excngPlnId": "On",
        "marketUnit": "Individual",
        "language": "English",
        "docType": "SBC",
        "planName": "Example",
        "planType": "HMO",
        "coveragePeriod": "01/01/2027 - 12/31/2027",
        "networkID": "Pathway X Tiered Hospital",
        "planStatus": "New/Renew",
    }
    assert sbc.match(row, "0FUB", "Example", "VA", "Pathway X Tiered Hospital")
    assert not sbc.match(row, "0FUB", "Example", "VA", "Pathway HMO")
    assert not sbc.match(
        row | {"excngPlnId": "Off"},
        "0FUB",
        "Example",
        "VA",
        "Pathway X Tiered Hospital",
    )


def test_conditional_copays_cannot_be_treated_as_flat():
    with pytest.raises(ValueError):
        sbc.check_office(
            "No charge for the first 5 visits; then $10/visit, deductible does not apply",
            "10",
            "Not Applicable",
        )

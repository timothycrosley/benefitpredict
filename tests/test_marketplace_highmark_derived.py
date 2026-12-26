from decimal import Decimal

import pytest

from scripts.marketplace_highmark_derived import public_terms


def sample(**changes):
    entry = {
        "billing_code": "99213",
        "billing_code_type": "CPT",
        "negotiation_arrangement": "ffs",
    }
    price = {
        "billing_class": "professional",
        "negotiated_type": "derived",
        "setting": "outpatient",
        "expiration_date": "2027-01-01",
        "service_code": ["11"],
        "negotiated_rate": Decimal("89.55"),
    }
    return public_terms(entry, {**price, **changes})


def test_derived_singleton_office():
    assert sample() == [("99213", "primary", "11", 8955)]


@pytest.mark.parametrize(
    "changes",
    [
        {"setting": "inpatient"},
        {"setting": "both"},
        {"billing_class": "institutional"},
        {"negotiated_type": "negotiated"},
        {"service_code": ["11", "22"]},
        {"service_code": ["22"]},
        {"expiration_date": "2026-01-01"},
        {"billing_code_modifier": ["25"]},
        {"additional_information": "special conditions"},
        {"negotiated_rate": Decimal("42.345")},
        {"negotiated_rate": Decimal("NaN")},
    ],
)
def test_refuse_ambiguous_claims(changes):
    assert not sample(**changes)

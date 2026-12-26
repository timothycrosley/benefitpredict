"""Admission alternatives must remain separable even at shared hospital addresses."""

import pytest

from scripts.marketplace_admission_scopes import classify, review

CTX = {"negotiation_arrangement": "ffs", "severity_of_illness": ""}
PRICE = {
    "setting": "inpatient",
    "billing_class": "institutional",
    "negotiated_type": "negotiated",
    "service_code": [],
    "billing_code_modifier": [],
    "additional_information": "",
    "negotiated_rate": "12345.67",
    "expiration_date": "9999-12-31",
}


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({}, (1234567, "plain")),
        ({"additional_information": "RC[0100-0219]"}, (1234567, "revenue conditions")),
        ({"additional_information": None}, (None, "other conditions")),
        ({"negotiated_rate": "NaN"}, (None, "amount unresolved")),
        ({"negotiated_rate": "23.123"}, (None, "amount unresolved")),
        ({"expiration_date": "2025-12-31"}, (None, "other terms")),
        ({"billing_code_modifier": ["25"]}, (None, "other terms")),
        ({"billing_class": "professional"}, (None, "other terms")),
        ({"service_code": ["11"]}, (None, "other terms")),
    ],
)
def test_terms(changes, expected):
    assert classify(CTX, PRICE | changes) == expected


def test_independent_entities_and_branches():
    def group(name, ids):
        return [
            0,
            {
                "network_name": ["test"],
                "provider_groups": [
                    {
                        "npi": ids,
                        "tin": {"type": "ein", "value": name, "business_name": name},
                    }
                ],
            },
        ]

    source = {
        "state": "WA",
        "network": "test",
        "sha": "abc",
        "groups": {"1": group("A", ["a", "b"]), "2": group("B", ["b"])},
        "rows": [
            {
                "item": 1,
                "rate": 2,
                "code": "MS-DRG-807",
                "context": CTX,
                "terms": {
                    "provider_references": [1, 2],
                    "negotiated_prices": [
                        PRICE,
                        PRICE | {"additional_information": "RC[0100-0219]"},
                    ],
                },
            }
        ],
    }
    sites = {
        ("WA", "a"): [("53033", "c1", "A", "Yes")],
        ("WA", "b"): [("53033", "c2", "B", "Yes")],
    }
    rows = review(source, sites, {"53033": {"h"}}, {})
    assert len(rows) == 6
    assert {r["billers"] for r in rows if r["npi"] == "a"} == {1}
    assert {r["billers"] for r in rows if r["npi"] == "b"} == {2}
    assert sum(r["single"] for r in rows) == 2
    assert sum(r["identity"] == "exact" for r in rows) == 4
    assert sum(r["terms"] == "plain" for r in rows) == 3
    assert not any(r["patient_estimate"] or r["matched"] for r in rows)


def test_only_routed_products_survive():
    from scripts.marketplace_admission_alternatives import partition

    ids = {"94968KS0090018", "94968KS0100007", "94968KS0110001"}
    got = partition(ids, [{"plan_id": "94968KS009"}, {"plan_id": "94968KS010"}])
    assert got["routed"] == ["94968KS0090018", "94968KS0100007"]
    assert got["held_missing_product"] == ["94968KS0110001"]

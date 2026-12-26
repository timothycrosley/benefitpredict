import pytest

from scripts.marketplace_in_anthem_co import label, terms


def test_singleton_and_pool_are_separate():
    group = {"tin": {"type": "npi", "value": "1"}, "npi": [1]}
    ref = {"network_name": ["A"], "provider_groups": [group]}
    assert label(ref, {"1"}) == ("A", "self", "1")
    ref["network_name"].append("B")
    assert label(ref, {"1"}) == ("mixed", "self", "1")
    group["npi"].append(2)
    assert label(ref, {"1"}) == ("mixed", "pooled", None)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("service_code", ["11"]),
        ("setting", "inpatient"),
        ("negotiated_rate", "123.456"),
        ("expiration_date", "2026-12-31"),
        ("additional_information", "conditional"),
        ("billing_code_modifier", ["26"]),
    ],
)
def test_scope_controls(field, bad):
    row = {
        "setting": "outpatient",
        "service_code": ["22"],
        "expiration_date": "9999-12-31",
        "negotiated_rate": "123.45",
    }
    assert terms(row, "CPT", "ffs")
    assert not terms(row, "CPT", "bundle")
    assert not terms(row | {field: bad}, "CPT", "ffs")

from collections import Counter

import pytest

from scripts.marketplace_fl_68398 import check_groups, check_terms, same_name


def test_inpatient_only():
    term = {"billing_class": "institutional", "setting": "inpatient", "rows": 23}
    assert check_terms([term]) == 23
    for values in (
        [],
        [{**term, "setting": "outpatient"}],
        [term, {**term, "billing_class": "professional"}],
    ):
        with pytest.raises(ValueError):
            check_terms(values)


def test_billing_name():
    assert same_name("Example & Co.", "EXAMPLE AND CO")
    assert not same_name("Example Hospital Home Health", "EXAMPLE HOSPITAL")
    assert not same_name("Example Hospital", "EXAMPLE HOSPITAL INC")
    assert not same_name("", "")


def test_rate_scope_preserves_raw_labels():
    group = {
        "provider_group_id": 5,
        "network_name": ["Florida Provider Network"],
        "provider_groups": [
            {
                "tin": {"value": "test", "business_name": "Foreign Practice"},
                "npi": ["abc", "def"],
            }
        ],
    }
    header = {
        "last_updated_on": "2026-12-01",
        "reporting_entity_name": "UnitedHealthcare of Florida Inc.",
        "provider_references": [group],
    }
    assert check_groups(header, {5}) == Counter(
        [(5, k, "Foreign Practice", "test") for k in ("abc", "def")]
    )
    assert not check_groups(header, {6})
    group["network_name"] = ["Other"]
    with pytest.raises(ValueError):
        check_groups(header, {5})

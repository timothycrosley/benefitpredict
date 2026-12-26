import pytest

from scripts.marketplace_rbis_benefits_compare import (
    KEYS,
    bcbs_visit,
    compare,
    normalized,
)


def test_conditional_and_multiple_charges_held():
    row = {
        "primary_copay": "20",
        "primary_coinsurance": "No Charge after deductible",
        "primary_coverage": "Covered",
    }
    assert normalized(row, "primary") is None
    row.update(primary_copay="Not Applicable")
    assert normalized(row, "primary") == "No Charge after deductible"
    row.update(primary_coinsurance="30 Coinsurance after deductible")
    assert normalized(row, "primary") == "30% after deductible"
    row.update(primary_coverage="Not Covered")
    assert normalized(row, "primary") is None
    assert (
        bcbs_visit(
            {
                "after_deductible_cents": 0,
                "first_three_combined_office_or_virtual_cents": 2000,
            }
        )
        is None
    )
    with pytest.raises(ValueError):
        bcbs_visit({"copay_cents": 101})


def test_crosswalk_preserves_unmatched_ambiguous_and_conflict():
    r = dict.fromkeys(KEYS, 100)
    ref = dict(r, source="example", primary="$20", specialist="$40")
    assert compare("id", ref, {})["status"] == "missing"
    assert compare("id", ref, r)["status"] == "partial"
    for key, amount in [("primary", "20"), ("specialist", "40")]:
        r[key + "_coverage"] = "Covered"
        r[key + "_copay"] = amount
        r[key + "_coinsurance"] = "Not Applicable"
    row = compare("id", ref, r)
    assert row["status"] == "agree"
    assert not row["same_url"] and not row["candidate_2027"]
    r["oop_family_cents"] = 101
    assert compare("id", ref, r)["status"] == "conflict"

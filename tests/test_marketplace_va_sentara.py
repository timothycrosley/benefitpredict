import pytest

from scripts.marketplace_va_sentara import filter_rows


def drug():
    return {
        "rxnorm_id": "123",
        "drug_name": "Test",
        "plans": [
            {
                "plan_id": pid,
                "plan_id_type": "HIOS-PLAN-ID",
                "years": [2027],
                "drug_tier": "SPECIALTY-DRUGS",
                "prior_authorization": True,
                "step_therapy": False,
                "quantity_limit": True,
            }
            for pid in ("A", "B")
        ],
    }


def test_preserve_restrictions_and_exclude_conflicting_drugs():
    first = drug()
    second = drug() | {"rxnorm_id": "456"}
    second["plans"].append(second["plans"][0] | {"drug_tier": "UNKNOWN"})
    drugs, audit = filter_rows([first, second], ["A", "B"])
    assert set(drugs) == {"123"}
    assert (
        drugs["123"]["prior_authorization"]
        and drugs["123"]["quantity_limit"]
        and not drugs["123"]["step_therapy"]
    )
    assert audit["accepted_plan_drugs"] == 2 and audit["unique_plan_drugs"] == 4
    assert "456" in audit["conflicts"]


def test_duplicate_ingredient_key_or_inconsistent_plans():
    for patch in (
        {"years": [2026]},
        {"step_therapy": True},
        {"drug_tier": "OTHER"},
        {"prior_authorization": "False"},
        {"plan_id": "C"},
    ):
        row = drug()
        row["plans"][0].update(patch)
        with pytest.raises(ValueError):
            filter_rows([row], ["A", "B"])
    with pytest.raises(ValueError):
        filter_rows([drug(), drug()], ["A", "B"])

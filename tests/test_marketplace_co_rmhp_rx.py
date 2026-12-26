import pytest

from scripts import marketplace_co_rmhp_rx as pharmacy


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0% coinsurance", "No Charge after deductible"),
        ("$75 copay /prescription", "$75 after deductible"),
        ("$25 copay /prescription, deductible does not apply", "$25"),
        ("No Charge, deductible does not apply", "No Charge"),
    ],
)
def test_issuer_deductible_scope(raw, expected):
    assert pharmacy.charge(raw) == expected


def test_hold_unrecognized_condition():
    with pytest.raises(ValueError):
        pharmacy.charge("$15 copay /prescription for some pharmacies")


def test_competing_limits_rejected():
    pid = "97879CO0380019"
    terms = {
        "deductibles": [[0, 0]],
        "drug": "Yes, Prescription drugs - $4,500 Individual / $9,000 Family Deductible does not apply to Tier 1 and Tier 2 drugs. There are no other deductibles.",
    }
    cms = {
        "integrated_ded": "No",
        "drug_ded_individual_cents": 450000,
        "drug_ded_family_cents": 900000,
    }
    tiers = [
        "No Charge",
        "$25",
        "40% after deductible",
        "45% after deductible",
        "50% after deductible",
    ]
    assert pharmacy.separate(pid, terms, cms, tiers) == [450000, 900000]
    with pytest.raises(ValueError):
        pharmacy.separate(pid, terms, {**cms, "drug_ded_family_cents": None}, tiers)
    with pytest.raises(ValueError):
        pharmacy.separate(
            pid, terms, cms, ["No Charge", "$25 after deductible", *tiers[2:]]
        )


def test_missing_tier_or_specialty_rejected():
    rows = [
        [
            f"Tier {i} - {label}",
            "No Charge, deductible does not apply",
            "Not Covered",
            "",
        ]
        for i, label in enumerate(pharmacy.LABELS, 1)
    ]
    with pytest.raises(ValueError, match="Supply"):
        pharmacy.verify_rows(rows)
    with pytest.raises(ValueError, match="Missing"):
        pharmacy.verify_rows(rows[:-1])
    rows[0][2] = "Covered"
    with pytest.raises(ValueError, match="network"):
        pharmacy.verify_rows(rows)

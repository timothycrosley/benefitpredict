import pytest

from scripts.marketplace_connecticut import (
    AREAS,
    EXPECTED,
    alternative_terms,
    check_areas,
    review,
)


def test_historical_locations():
    counties = {
        code: [name + " County", str(i)]
        for i, (code, (name, _)) in enumerate(AREAS.items(), 1)
    }
    rates = {code: {"silver21": cents / 100} for code, (_, cents) in AREAS.items()}
    check_areas(counties, rates)
    rates["09003"]["silver21"] += 0.01
    with pytest.raises(ValueError, match="age-21"):
        check_areas(counties, rates)
    counties["09110"] = counties.pop("09001")
    with pytest.raises(ValueError, match="traditional"):
        check_areas(counties, rates)


@pytest.mark.parametrize(
    ("field", "change"),
    [
        ("EXCHANGE", "No"),
        ("MARKET", "Small Group"),
        ("PLAN_CAT", "Terminated"),
        ("METAL", "Silver"),
        ("EFF_DT_PLAN", "01/01/2026"),
    ],
)
def test_wrong_roster(field, change):
    sample = []
    for code, metals in EXPECTED.items():
        for metal, count in metals.items():
            for _ in range(count):
                sample.append(
                    {
                        "PLAN_ID": code + "CT" + str(len(sample)).zfill(7),
                        "PLAN_CAT": "New" if len(sample) < 14 else "Renewing",
                        "METAL": metal,
                        "ISSUER_ID": code,
                        "EFF_DT_PLAN": "01/01/2027",
                        "EXCHANGE": "Yes",
                        "MARKET": "Individual",
                        "STATE": "CT",
                    }
                )
    review(sample)
    sample[0][field] = change
    with pytest.raises(ValueError):
        review(sample)


def test_alternative_network():
    item = alternative_terms("76962CT0130002", "Value Bronze Alternative EPO", "Bronze")
    assert item["copays_usd"] == {
        "primary": 60,
        "urgent": 100,
        "mental_health_office": 60,
    }
    with pytest.raises(ValueError):
        alternative_terms("76962CT0130002", "Choice Bronze Alternative EPO", "Bronze")


def test_cbi_sbc_conflict():
    from scripts.marketplace_connecticut import confirm_sbc

    design = {
        "family": {"ded": [[8000, 16000]], "max": [[12000, 24000]]},
        "benefits": {
            "Primary care": "$60",
            "Specialist": "$120",
            "Urgent care": "$120",
        },
    }
    assert confirm_sbc("76962CT0010001", {"design": design})["id"].endswith("-00,01")
    design["family"]["max"][0][0] = 11000
    with pytest.raises(ValueError, match="SBC"):
        confirm_sbc("76962CT0010001", {"design": design})

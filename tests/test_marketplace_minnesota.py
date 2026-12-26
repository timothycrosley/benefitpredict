from collections import defaultdict

import pytest

from scripts.marketplace_minnesota import audit, schedules


@pytest.fixture
def sample():
    header = dict(
        zip(
            "ABCDEFG",
            (
                "Insurance Company",
                "Plan ID",
                "Plan Name",
                "Provider Look Up Information",
                "Formulary Information",
                "Metal Level",
                "Lac Qui Parle",
            ),
        )
    )
    plan = dict(
        zip(
            "ABCDEFG",
            (
                "Blue Plus",
                "57129MN0090004",
                "Easy Compare Bronze",
                "Provider",
                "Formulary",
                "Expanded Bronze",
                "1",
            ),
        )
    )
    rows = {1: header, 2: plan}
    for i, (category, count) in enumerate(
        [
            ("Catastrophic", "0"),
            ("Bronze and Expanded Bronze", "1"),
            ("Silver", "0"),
            ("Gold", "0"),
            ("Medical", "1"),
        ],
        3,
    ):
        rows[i] = {"A": "Total number of " + category, "F": category, "G": count}
    filings = {
        plan["B"]: {
            "metal": "Bronze",
            "name": "Easy Compare HSA Bronze",
            "submission": "example",
        }
    }
    return (
        rows,
        defaultdict(set),
        filings,
        {"27073": ["Lac qui Parle County"]},
        {"27073": {"issuers": ["Blue Plus"]}},
    )


def test_coverage_and_source_statuses(sample):
    sample[1][2, "E"].update(
        ["https://example.org/2026/old", "https://example.org/2027/new"]
    )
    listings, sources = audit(*sample)
    assert len(listings) == 1 and listings[0][0] == "27073"
    assert (
        listings[0][3] == "Easy Compare Bronze"
        and listings[0][9] == "Easy Compare HSA Bronze"
    )
    assert {r["status"] for r in sources} == {
        "stale source",
        "missing file",
        "insufficient matching evidence",
    }


@pytest.mark.parametrize(
    "case", ["duplicate", "flag", "issuer", "total", "metal", "easy"]
)
def test_rejects_unresolved_discrepancies(sample, case):
    rows, _, filings, _, bench = sample
    if case == "duplicate":
        rows[9] = rows[2]
    elif case == "flag":
        rows[2]["G"] = "partial"
    elif case == "issuer":
        bench["27073"]["issuers"] = ["Other"]
    elif case == "total":
        rows[7]["G"] = "0"
    elif case == "metal":
        rows[2]["F"] = "Gold"
    else:
        filings[rows[2]["B"]]["name"] = "Alternate design"
    with pytest.raises(ValueError):
        audit(*sample)


def test_csr_separate_from_standard_and_primary_limit():
    text = """2027 Easy Compare Plan Costs
Silver Silver
Coverage Gold (CSR*) (Standard) Bronze
Preventive care FREE FREE FREE FREE
Primary care visit Four primary care office visits per calendar year
$40 $50 $50 $75
are free, then co-pays apply
Urgent care $60 $90 $90 $120
Specialist visit $80 $120 $120 $160
Mental health $40 $50 $50 $75
Occupational $45 $60 $60 $80
Amount you must pay $2,100 $2,800 $5,000 $8,000
insurance plan begins to pay $4,200 $5,600 $10,000 $16,000
Emergency room 20% 30% 30% 50%
Inpatient hospital 20% 30% 30% 50%
Imaging 20% 30% 30% 50%
Laboratory 20% 30% 30% 50%
Outpatient facility 20% 30% 30% 50%
The most you pay $8,300 $8,400 $9,700 $10,200
to pay 100% $16,600 $16,800 $19,400 $20,400"""
    terms = schedules(text)
    assert (
        terms["Silver"]["deductible"] == 5000
        and terms["Silver CSR 73"]["deductible"] == 2800
    )
    assert terms["Expanded Bronze"]["oop_family"] == 20400
    with pytest.raises(ValueError, match="Primary care limits"):
        schedules(text.replace("Four", "Five"))

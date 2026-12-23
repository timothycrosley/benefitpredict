import pytest

from scripts import national_massachusetts as ma
from scripts.national_readiness import STATES, evaluate


def audit():
    filings, catalog, geography, medicaid = [], [], [], []
    for state in sorted(STATES):
        pid = f"12345{state}0010001"
        filings.append(dict(state=state, year="2027", hios_id=pid, pricing="all files passed",
                            projected_member_months="12", base_calculator_id=pid))
        catalog.append(dict(state=state, year="2027", calculator_id=pid, hios_id=pid,
                            benefits="catalog", premiums="True", pricing="all files passed",
                            price_file_count="1", counties="1", clinician_counties="1",
                            pharmacy_counties="1", facility_index_counties="1", drug_list_counties="1"))
        geography.append(dict(state=state, unmatched_areas="", registry_records="1",
                              clinician_records="1", hospitals="1", surgery_centers="1",
                              health_centers="1", zip_county_pairs="1", catalog_areas="1"))
        if state != "WA":
            medicaid.append(dict(state=state, county_filter="True", min_related_topics="27", max_related_topics="27",
                                 unresolved="0", plan_count="1", towns="0"))
    services = [{"id": f"service{i}"} for i in range(27)]
    plans = [{"id": f"plan{i}"} for i in range(5)]
    wa = dict(counties=dict.fromkeys(range(39)), services=services, plans=plans,
              priorAuth={s["id"]: {p["id"]: {"status": "reviewed"} for p in plans}
                         for s in services})
    return filings, catalog, geography, medicaid, wa, 2027


def test_wa_reference_and_unpaired_plan():
    inputs = audit()
    target = inputs[0][0]
    target.update(base_calculator_id="", pricing="different year", projected_member_months="960")
    result = evaluate(*inputs)
    assert len(result) == 51
    assert result[0]["state"] == target["state"]
    assert result[0]["unpriced_member_months"] == 960
    assert result[0]["benefits"] == result[0]["catalog"] == 0
    assert next(r for r in result if r["state"] == "WA")["status"] == "reference"


def test_partial_does_not_count_as_complete():
    inputs = audit()
    for table in inputs[:2]:
        table[0]["pricing"] = "partial"
    inputs[1][0]["pharmacy_counties"] = "0"
    inputs[3][0]["min_related_topics"] = "0"
    row = evaluate(*inputs)[0]
    assert row["price_evidence"] == 1 and row["all_price_files"] == 0
    assert {"pharmacy", "all_price_files", "Medicaid topics"} <= set(row["gaps"].split(" | "))


@pytest.mark.parametrize("field,value", [
    ("year", "2026"), ("price_file_count", "0"), ("counties", "0"),
    ("clinician_counties", "2"), ("hios_id", "bad"),
])
def test_reject_invalid_catalog_link(field, value):
    inputs = audit()
    inputs[1][0][field] = value
    with pytest.raises(ValueError):
        evaluate(*inputs)


def test_reject_duplicate_or_missing_baseline():
    inputs = audit()
    inputs[0].append(inputs[0][0])
    with pytest.raises(ValueError):
        evaluate(*inputs)
    inputs = audit()
    inputs[4]["priorAuth"].clear()
    with pytest.raises(ValueError):
        evaluate(*inputs)


def test_first_tier_coinsurance_and_copay_are_not_adjacent():
    rows = [[], ["Copay", "", "", "Coinsurance"],
            ["In Network (Tier 1)", "In Network (Tier 2)", "Out of Network", "In Network (Tier 1)"]]
    assert ma.tier_one(rows, 0) == (0, 3)
    assert ma.copay("Not Applicable", "35.00% Coinsurance after deductible") == "35% after deductible"
    assert ma.copay("Not Applicable", 0.25) == "25%"
    assert ma.copay(35, "0.00% Coinsurance after deductible") == "Copay $35, coinsurance 0% after deductible"
    assert ma.copay("No Charge", "No Charge") == "No Charge"
    rows[2][3] = "Out of Network"
    with pytest.raises(ValueError):
        ma.tier_one(rows, 0)

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

spec = spec_from_file_location("complaints", Path(__file__).parents[1] / "scripts" / "complaints.py")
source = module_from_spec(spec)
spec.loader.exec_module(source)


def test_business_aliases_missing_rows_and_schema_changes():
    row = dict(business_id="89898", business="Regence Blue Shield", openedyear="2025",
               businesscategory="Insurance", total="13")
    result = source.complaints([row], [2025])
    assert result["regence"]["counts"] == [13]
    assert result["chpw"]["counts"] == [None]
    for rows in [[], [row, row], [dict(row, business="Regence Oregon")], [dict(row, businesscategory="Health Care")]]:
        with pytest.raises(ValueError):
            source.complaints(rows, [2025])


def test_approval_rates_are_weighted_exclude_overlapping_reports_and_use_latest_year(monkeypatch):
    monkeypatch.setattr(source, "SERVICES", {"73721": "MRI"})
    monkeypatch.setattr(source, "DRUGS", {"Semaglutide": "OZEMPIC|WEGOVY"})
    row = {"Year": "2024", "Request": source.HIGH_VOLUME, "Service category": "Outpatient Med-Surg",
           "Code": "73721", "Carrier": "A", "Approval rate": "0.5", "Number of requests per code": "100"}
    other = dict(row, **{"Carrier": "B", "Approval rate": "0.9", "Number of requests per code": "300"})
    prescription = {"Service category": "Prescription Drugs", "Drug name": "NA"}
    rows = [row, other, dict(other, Request="Codes with the highest percentage"), dict(row, Year="2023"),
            dict(row, **prescription, **{"Drug brand names": "Ozempic"}),
            dict(other, **prescription, **{"Drug brand names": "WEGOVY"})]
    result = source.authorizations(rows)
    assert result["year"] == 2024
    assert [x["approvedPercent"] for x in result["examples"]] == [80, 80]
    assert all(x["requests"] == 400 and x["carriers"] == 2 for x in result["examples"])
    with pytest.raises(ValueError):
        source.authorizations(rows + [dict(row, **{"Approval rate": "1.25"})])
    with pytest.raises(ValueError):
        source.authorizations(rows[:2])


def test_snapshot_survives_bad_refresh(monkeypatch, tmp_path):
    target = tmp_path / "snapshot.json"
    old = '{"years":[2025],"approval":{"year":2024},"businesses":{"chpw":{"counts":[2]}}}'
    target.write_text(old)
    monkeypatch.setattr(source, "collect", lambda client: {
        "years": [2025], "approval": {"year": 2024}, "businesses": {"chpw": {"counts": [None]}}})
    with pytest.raises(ValueError):
        source.refresh(target)
    assert target.read_text() == old


def test_time_averages_use_request_type_counts_and_withhold_single_carrier(monkeypatch):
    monkeypatch.setattr(source, "SERVICES", {"73721": "MRI"})
    monkeypatch.setattr(source, "DRUGS", {})
    row = {"Year": "2024", "Request": source.HIGH_VOLUME, "Service category": "Outpatient Med-Surg",
           "Code": "73721", "Carrier": "A", "Approval rate": "0.5", "Number of requests per code": "100",
           "Standard - Number of requests": "10", "Standard - Avg response time": "12",
           "Expedited - Number of requests": "90", "Expedited - Avg response time": "1"}
    other = {**row, "Carrier": "B", "Standard - Number of requests": "30",
             "Standard - Avg response time": "4", "Expedited - Number of requests": ""}
    example, = source.authorizations([row, other])["examples"]
    assert example["standard"] == {"requests": 40, "hours": 6}
    assert "expedited" not in example
    with pytest.raises(ValueError):
        source.authorizations([row, {**other, "Standard - Avg response time": "-1"}])

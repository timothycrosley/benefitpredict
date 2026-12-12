import json

import pytest

from benefitpredict.regions.wa.king import areas


def test_enrollment_uses_exact_plan_and_all_rating_areas():
    text = """HIOS Plan ID: 123
Effective Date: 1/1/2027
Plan Geographic Availability
1  Yes  King
2  Yes  Kitsap and Lewis
3  No
4  Yes  Pend Oreille, Spokane, and Stevens
5  N/A
6  No
7  No
8  No
9  Yes  Walla Walla
Plan Rates
HIOS Plan ID: 456"""
    assert dict(areas.enrollment(text, "2027", {"123"})) == {
        "123": ["King", "Kitsap", "Lewis", "Pend Oreille", "Spokane", "Stevens", "Walla Walla"]
    }
    for broken in ["4  Yes", "Spokane", "2027", "King"]:
        with pytest.raises(ValueError):
            list(areas.enrollment(text.replace(broken, "unexpected"), "2027", {"123"}))


def test_medical_directory_excludes_pharmacies_and_other_plans():
    entry = dict(facility_type=["HOSPITAL"], plans=[dict(years=[2026, 2027], plan_id="WA1")],
                 addresses=[dict(state="OR", city="PORTLAND", address="1 Main St")])
    records = [entry, dict(entry, facility_type=["PHARMACY"]), dict(entry, plans=[dict(years=[2027], plan_id="WA2")])]
    assert list(areas.medical_facilities(records, {"2027:WA1"})) == [("2027:WA1", "OR", "Portland")]


def test_hospital_directory_checks_empty_counties():
    empty = {"Skamania", "Douglas", "Wahkiakum"}
    text = "NETWORK HOSPITALS BY COUNTY\n" + "\n".join(c + ("*\nnone" if c in empty else "\nHospital") for c in areas.COUNTIES)
    assert areas.hospitals(text) == sorted(areas.COUNTIES - empty)
    with pytest.raises(ValueError):
        areas.hospitals(text.replace("King", "Missing"))


def test_failed_refresh_does_not_overwrite_snapshot(tmp_path):
    path = tmp_path / "data"
    path.mkdir()
    target = path / "areas.json"
    old = {"years": {"2027": {"plans": {"WA": {"cities": {"WA": ["Seattle"]}}}}}}
    target.write_text(json.dumps(old))
    with pytest.raises(ValueError):
        areas.publish(tmp_path, {"2027": {"plans": {"WA": {}}}}, {})
    assert json.loads(target.read_text()) == old


def test_registry_leads_exclude_inactive_and_non_primary_clinicians():
    from io import BytesIO
    from benefitpredict.regions.wa.king.area_leads import addresses

    rows = BytesIO(
        b"NPI,Provider Business Practice Location Address City Name,"
        b"Provider Business Practice Location Address State Name,Healthcare Provider Taxonomy Code_1,"
        b"NPI Deactivation Date\n"
        b'"1","SEATTLE","WA","207Q00000X",""\n'
        b'"2","SEATTLE","WA","207Q00000X","20250101"\n'
        b'"3","SEATTLE","WA","2085R0202X",""\n'
        b'"4","PORTLAND","OR","207Q00000X",""\n'
    )
    assert list(addresses(rows, {b"1", b"2", b"3"})) == [(b"1", ("WA", "Seattle"))]


def test_rate_schedule_monitor_detects_partial_and_changed_filings():
    row = dict(id="a", premiums=[100, 125], carrier="regence", metal="Gold", standard=True)
    areas.verify_rates("2027", [row], [dict(row)])
    for changed in ([], [dict(row, id="b")], [row, row], [dict(row, premiums=[100, 126])], [dict(row, metal="Silver")]):
        with pytest.raises(ValueError):
            areas.verify_rates("2027", [row], changed)

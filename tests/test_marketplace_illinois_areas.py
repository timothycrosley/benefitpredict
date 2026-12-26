from scripts.marketplace_illinois_areas import possible

COUNTIES = {
    "17031": ["Cook County", "1"],
    "17097": ["Lake County", "2"],
    "17091": ["Kankakee County", "4"],
    "17063": ["Grundy County", "4"],
}
ROSTERS = {"27833": {"17031", "17097", "17063"}, "36096": set(COUNTIES)}


def test_regional_celtic_cannot_use_same_title_outside_schedule():
    assert possible("27833", "ILN001", {"1"}, ROSTERS, COUNTIES) == {"17031"}
    assert possible("27833", "ILN001", {"2", "4"}, ROSTERS, COUNTIES) == {
        "17097",
        "17063",
    }


def test_exclude_pos_counties_not_in_issuer_brochure():
    assert possible("36096", "ILN003", {"4"}, ROSTERS, COUNTIES) == {"17091"}
    assert possible("36096", "ILN009", {"4"}, ROSTERS, COUNTIES) == {"17091", "17063"}
    assert possible("36096", "ILN003", set(), ROSTERS, COUNTIES) == set()

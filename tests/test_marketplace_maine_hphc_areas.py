import pytest

from scripts.marketplace_maine_hphc_areas import enrollment


def clause(text):
    return f"Other section about Maine. 23 . Enrollment Areaj {text} 24 . Evidence of Coverage (EOC)j"


def test_enumeration_excludes_other_sections():
    scope = enrollment(
        clause("The Enrollment Area includes the counties of Knox, and York."),
        {"York": "23031", "Knox": "23013", "Oxford": "23017"},
    )
    assert scope == {"scope": "enumerated_counties", "named_fips": ["23013", "23031"]}


def test_ambiguous_or_unknown_counties_are_not_matched():
    text = clause("The Enrollment Area includes the counties of Knox, and York.")
    with pytest.raises(ValueError):
        enrollment(text, {"York": "23031"})
    with pytest.raises(ValueError):
        enrollment(text + text, {"York": "23031", "Knox": "23013"})


def test_state_and_provider_criteria_do_not_imply_any_county():
    assert enrollment(
        clause("The Enrollment Area includes the states of Maine, Vermont."), {}
    ) == {"scope": "state_named", "named_fips": []}
    assert enrollment(
        clause("The geographic area where Plan Providers are available."), {}
    ) == {"scope": "provider_defined", "named_fips": []}

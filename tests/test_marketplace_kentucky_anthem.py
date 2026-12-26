import pytest

from scripts.marketplace_kentucky_anthem import candidates

COUNTIES = {
    "21001": ["Adair County", "4"],
    "21003": ["Allen County", "4"],
    "21049": ["Clark County", "5"],
}


def test_transition_intersects_network_and_priced_geography():
    assert candidates(COUNTIES, "Pathway Transition HMO", {"4"}) == {"21003"}
    assert candidates(COUNTIES, "Pathway Transition HMO", {"5"}) == {"21049"}
    assert candidates(COUNTIES, "Pathway Transition HMO", set()) == set()


def test_pathway_uses_all_priced_counties():
    assert candidates(COUNTIES, "Pathway HMO", {"4"}) == {"21001", "21003"}


def test_unrecognized_network_is_held():
    with pytest.raises(ValueError, match="network"):
        candidates(COUNTIES, "Pathway", {"4", "5"})

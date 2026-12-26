import pytest

from scripts.marketplace_ak_individual import PREFIX, allowed, browser, intersections


def test_ak_positive_land_only():
    def row(county, zcta, land):
        return {
            "GEOID_COUNTY_20": county,
            "GEOID_ZCTA5_20": zcta,
            "AREALAND_PART": str(land),
        }

    scopes = intersections(
        [
            row("02050", "99550", 10),
            row("02050", "99610", 20),
            row("02050", "99700", 0),
            row("01003", "36561", 30),
            row("02050", "", 50),
        ]
    )
    assert scopes == {"02050": {"995": {"99550"}, "996": {"99610"}}}
    assert PREFIX == {"995": "1", "996": "2", "997": "2", "998": "3", "999": "3"}
    with pytest.raises(ValueError, match="ZIP code"):
        intersections([row("02050", "99401", 1)])


def test_ak_county_service_control():
    attrs = {
        "38344AK1060001": {"ServiceAreaId": "AKS001"},
        "73836AK0940001": {"ServiceAreaId": "AKS002"},
    }
    areas = {("AK", "38344", "AKS001", ""): (), ("AK", "73836", "AKS002", "02020"): ()}
    assert allowed(attrs, areas, "02020") == attrs.keys()
    assert allowed(attrs, areas, "02050") == {"38344AK1060001"}
    for key, value in [
        (("AK", "38344", "AKS001", "02020"), ()),
        (("AK", "73836", "AKS002", "02020"), ("99501",)),
    ]:
        with pytest.raises(ValueError, match="partial service area"):
            allowed(attrs, {**areas, key: value}, "02020")


def test_ak_browser_requires_prefix():
    text = browser({}, {"02020995": ["Anchorage Municipality", "1", []]})
    assert "const key=county.value+zip3.value" in text
    assert "if(!county.value||!zip3.value||!Object.hasOwn(data,key))" in text
    assert "zip3.replaceChildren(new Option('Select prefix',''))" in text
    assert "county.onchange=changeCounty" in text
    assert "cannot establish address or plan eligibility" in text

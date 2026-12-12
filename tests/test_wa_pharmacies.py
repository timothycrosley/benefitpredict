"""Guard plan evidence, location assignment and county bundle boundaries."""

import json
from pathlib import Path

import pytest

from scripts import wa_pharmacies as rx


def test_census_requires_complete_batch_and_matching_zip():
    addresses = {"1": ("1 A ST STE 2", "TACOMA", "98402"), "2": ("4 B ST", "TACOMA", "98402")}
    row = '1,,Match,Non_Exact,"1 A ST, TACOMA, WA, 98402","-122.44,47.25",123,R,53,053\n'
    other = '2,,Match,Exact,"4 B ST, TACOMA, WA, 98405","-122.44,47.25",123,R,53,053\n'
    assert rx.parse_census(row + other, addresses) == {"1": ("Pierce", [-122.44, 47.25])}
    with pytest.raises(ValueError, match="Incomplete"):
        rx.parse_census(row, addresses)
    with pytest.raises(ValueError, match="Unexpected"):
        rx.parse_census(row * 2, addresses)
    with pytest.raises(ValueError, match="coordinates"):
        rx.parse_census(row.replace("47.25", "40.15") + other, addresses)


def test_exact_store_precedes_shared_switchboard():
    street = "915 GOETHALS DR"
    directory = [(name, street, "RICHLAND", "99352", 16, True, "5095550000")
                 for name in ("COMMUNITY", "COMMUNITY EAST")]
    record = dict(name="COMMUNITY", street=street, city="RICHLAND", zip="99352",
                  phone="5095550000", npi="1234567890", plans=["2027:WA"], date="2026-12-11")
    result = rx.pharmacies.build(directory, [record], kaiser=())
    first, second = result["rows"]
    assert first["network"] == 0 and first["page"] == 16
    assert second["page"] == 16 and "network" not in second


def test_census_then_zip_area_for_non_chpw_stores():
    stores = [dict(name=str(i), street="1 MAIN ST", zip="98092") for i in range(4)]
    counties = {rx.key(stores[0]): "Pierce", rx.key(stores[1]): "King"}
    geo = {"2": ("Pierce", [-122.24, 47.24])}
    local = rx.split(stores, counties, geo, {"98092": "Pierce"}, {"98092": ["Pierce", "King"]}, {})
    assert "King" not in local
    assert local["Pierce"] == [stores[0], stores[2], stores[3]]
    assert "zipApproximation" not in stores[0] and "zipApproximation" not in stores[2]
    assert stores[2]["point"] == [-122.24, 47.24]
    assert stores[3]["zipApproximation"]


def test_finder_lead_never_creates_network_and_bad_coordinates_are_rejected(tmp_path):
    item = dict(id="1234567890", pharmacyTypes=["retail"], name="STORE", longitude=-122.9, latitude=46.18,
                address=dict(state="WA", city="BELLINGHAM", postalCode="98225", line=["300 E SUNSET DR"]))
    other = dict(item, id="0000000000", address=dict(item["address"], state="OR"))
    (tmp_path / "reg-98225.json").write_text(json.dumps([item, other]))
    rows = []
    pins = rx.add_regence_stores(tmp_path, rows, {"98225": "Whatcom"}, {"98225": [48.75, -122.48]})
    assert not pins
    assert len(rows) == 1 and "network" not in rows[0] and "page" not in rows[0]


def test_wa_pharmacy_bundles():
    seen = set()
    files = {}
    for county in rx.COUNTIES.keys() - {"King"}:
        data = Path("site/wa") / rx.slug(county) / "data"
        for name in ("pharmacies.json", "pharmacy-finders.json"):
            files[data / name] = json.loads((data / name).read_text())
        directory = files[data / "pharmacies.json"]
        finder = files[data / "pharmacy-finders.json"]["matches"]
        rows = directory["rows"]
        keys = {rx.key(s) for s in rows}
        assert len(keys) == len(rows) and seen.isdisjoint(keys)
        seen.update(keys)
        assert finder.keys() <= keys
        assert directory["chpwUpdated"].keys() == {"2026", "2027"}
        for store in rows:
            assert "Participating Pharmacies" not in store["street"]
            if "network" in store:
                assert store["npi"] and directory["networks"][store["network"]]
            if "page" in store:
                assert store["page"] >= 15 and isinstance(store["ninety"], bool)
            if "point" in store:
                assert rx.point(store["point"]) == store["point"]
            direct = finder.get(rx.key(store), {}).get("regence")
            if isinstance(direct, dict):
                assert direct["npi"] in store["npi"].split(", ")
    stats = rx.counts(files)
    assert stats["counties"] >= 37
    assert stats["page"] > 600 and stats["network"] > 500
    assert stats["point"] >= stats["stores"] * 0.75

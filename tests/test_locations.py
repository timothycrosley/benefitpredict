import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
try:
    from scripts import finder_matches, locations
finally:
    sys.path.pop(0)


def test_census_requires_matching_zip_and_reviewed_street():
    addresses = {str(i): ("747 Broadway", "Seattle", "98122") for i in range(5)}
    records = '''0,input,Match,Exact,"747 BROADWAY, SEATTLE, WA, 98122","-122.32,47.61"
1,input,Match,Non_Exact,"747 BROADWAY AVE, SEATTLE, WA, 98122","-122.32,47.61"
2,input,Match,Exact,"747 BROADWAY, SEATTLE, WA, 98125","-122.32,47.61"
3,input,Match,Non_Exact,"747 BROADWAY DR, SEATTLE, WA, 98122","-122.32,47.61"
4,input,Tie
'''
    assert locations.parse_batch(records, addresses) == {"0": [-122.32, 47.61], "1": [-122.32, 47.61]}
    with pytest.raises(ValueError, match="Incomplete"):
        locations.parse_batch("", addresses)
    with pytest.raises(ValueError, match="response ID"):
        locations.parse_batch(records + records, addresses)
    with pytest.raises(ValueError, match="bounds"):
        locations.parse_batch(records.replace("-122.32", "122.32"), addresses)


def test_points_only_from_exact_finder_matches(tmp_path):
    store = {"name": "Store", "street": "100 Main St", "zip": "98125", "npi": "1234567890"}
    address = {"line": [store["street"]], "state": "WA", "postalCode": "98125"}
    row = {"id": store["npi"], "name": "Store", "address": address, "longitude": "-122.3", "latitude": "47.7"}
    (tmp_path / "reg-98125.json").write_text(json.dumps([row]))
    assert finder_matches.regence_matches(tmp_path, [store])["Store|100 Main St|98125"]["point"] == [-122.3, 47.7]
    weak = {**store, "street": "100 Other St"}
    assert finder_matches.regence_matches(tmp_path, [weak])["Store|100 Other St|98125"] is True


from benefitpredict.regions.wa import wa_data_root


def test_published_points_use_directory_keys():
    data = wa_data_root() / "king/data"
    published = json.loads((data / "locations.json").read_text())
    community = json.loads((data / "community.json").read_text())
    stores = json.loads((data / "pharmacies.json").read_text())["rows"]
    keys = {
        "hospitals": set(community["hospitals"]),
        "pharmacies": {"|".join((s["name"], s["street"], s["zip"])) for s in stores},
        "centers": {"|".join((s["name"], s["address"], s["zip"])) for s in community["centers"]},
    }
    for group, expected in keys.items():
        points = published[group]
        assert points.keys() <= expected
        assert len(points) >= 0.9 * len(expected)
        for coords in points.values():
            assert locations.point(*coords) == coords

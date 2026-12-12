import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

spec = spec_from_file_location("finder_matches", Path(__file__).parents[1] / "scripts/finder_matches.py")
finder = module_from_spec(spec)
spec.loader.exec_module(finder)


def test_regence_matches_require_same_store_for_detailed_listing(tmp_path):
    store = {"name": "WALGREENS", "street": "859 NE NORTHGATE WAY", "zip": "98125", "npi": "1407863301"}
    address = {"line": ["859 Northeast Northgate Way"], "state": "WA", "postalCode": "98125"}
    row = {"id": store["npi"], "address": address, "name": "WALGREENS #4157"}
    key = "WALGREENS|859 NE NORTHGATE WAY|98125"
    for zipcode in ["98101", "98125", "98133"]:
        (tmp_path / f"reg-{zipcode}.json").write_text(json.dumps([row]))
    assert finder.regence_matches(tmp_path, [store])[key] == {
        "name": row["name"], "npi": row["id"], "zipSearch": "98125"
    }
    assert not finder.regence_matches(tmp_path, [{**store, "npi": "9999999999"}])
    assert not finder.regence_matches(tmp_path, [{**store, "street": "860 NE NORTHGATE WAY"}])
    assert finder.regence_matches(tmp_path, [{**store, "street": "859 OTHER RD"}]) == {
        "WALGREENS|859 OTHER RD|98125": True
    }

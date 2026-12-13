import json
from pathlib import Path


def test_ri_lists_and_conditions():
    folder = Path("site/us/rx/2027")
    index = json.loads((folder / "RI.json").read_bytes())
    plans = json.loads(Path("site/us/data/RI27/44007.json").read_bytes())["plans"]
    assert len(index) == len(plans) == 18
    for plan in plans:
        doc = json.loads((folder / (index[plan["id"]] + ".json")).read_bytes())
        assert doc["year"] == 2027
        rows = {name: doc["rules"][i] for name, i, _ in doc["rows"]}
        if plan["name"].startswith("Neighborhood"):
            assert len(doc["rows"]) == 3880
            assert rows["febuxostat tab 40 mg"][1] == "?10"
            assert "step not met" in rows["febuxostat tab 40 mg"][2]
        else:
            assert len(doc["rows"]) == 3050
            assert rows["febuxostat tab 40 mg, 80 mg (Uloric)"][1] == "000"
            assert any(
                n.startswith("OZEMPIC-") and r[1] == "101" for n, r in rows.items()
            )

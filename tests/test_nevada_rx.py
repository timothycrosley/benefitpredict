import json
from pathlib import Path

from scripts.national_nevada_rx import LISTS


def test_nevada_restrictions_and_rosters():
    folder = Path("site/us/rx/2027")
    mapping = json.loads((folder / "NV.json").read_bytes())
    for group, (url, _, _, counts, tiers) in LISTS.items():
        keys = [key for pid, key in mapping.items() if pid[:7] in counts]
        assert len(keys) == sum(counts.values()) and len(set(keys)) == 1
        assert list(mapping.values()).count(keys[0]) == len(keys)
        data = json.loads((folder / (keys[0] + ".json")).read_bytes())
        assert data["year"] == 2027 and url in data["sources"]
        assert len(data["rows"]) == sum(tiers.values())
        rules = {name: data["rules"][i] for name, i, _ in data["rows"]}
        if group == "hpn":
            assert rules["anastrozole oral"][1] == "100"
            assert rules["CEQUR SIMPLICITY 2U 10PK"][1] == "110"
        if group == "imp":
            tier, flags, text = rules["ACCU-CHEK TES AVIVA PL"]
            assert (tier, flags) == ("Tier 3", "001")
            assert "150 Test Strips every 30 days" in text

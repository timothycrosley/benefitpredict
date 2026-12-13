import json
from pathlib import Path

from scripts.national_wellpoint_rx import URL


def test_maryland_select_scope_and_exceptions():
    folder = Path("site/us/rx/2027")
    mapping = json.loads((folder / "MD.json").read_bytes())
    keys = [key for pid, key in mapping.items() if pid.startswith("72545MD")]
    assert len(keys) == 10 and len(set(keys)) == 1
    assert list(mapping.values()).count(keys[0]) == 10
    doc = json.loads((folder / (keys[0] + ".json")).read_bytes())
    assert doc["year"] == 2027 and URL in doc["sources"]
    assert len(doc["rows"]) == 2333
    rows = {name.lower(): doc["rules"][index] for name, index, _ in doc["rows"]}
    tier, flags, detail = rows["descovy oral tablet 200-25 mg"]
    assert (tier, flags) == ("Non-formulary", "001")
    assert "pre-exposure prophylaxis" in detail
    assert (
        "Strength unspecified"
        in rows["pantoprazole sodium oral tablet delayed release"][2]
    )
    assert any(flags == "101" for _, flags, _ in rows.values())

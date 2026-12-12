from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

spec = spec_from_file_location("snapshot_qa", Path(__file__).parents[1] / "scripts" / "snapshot_qa.py")
qa = module_from_spec(spec)
spec.loader.exec_module(qa)


def test_publish_gate_rejects_older_missing_and_shrunken_sources():
    before = ({"Costs": "2026-12-11", "Directory": "2026-12-01"}, {"Drugs": 100, "Prices": 10})
    assert not qa.compare(before, (before[0], {"Drugs": 90, "Prices": 12}))
    assert len(qa.compare(before, ({"Costs": "2026-11-11"}, {"Drugs": 89}))) == 4

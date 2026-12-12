from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

spec = spec_from_file_location("snapshot_qa", Path(__file__).parents[1] / "scripts" / "snapshot_qa.py")
qa = module_from_spec(spec)
spec.loader.exec_module(qa)


def test_publish_gate_rejects_older_missing_and_shrunken_sources():
    before = ({"Costs": "2026-12-11", "Directory": "2026-12-01"}, {"Drugs": 100, "Prices": 10})
    assert not qa.compare(before, (before[0], {"Drugs": 90, "Prices": 12}))
    assert len(qa.compare(before, ({"Costs": "2026-11-11"}, {"Drugs": 89}))) == 4


def test_fingerprints_notice_color_and_span_changes():
    script = spec_from_file_location("check_sources", Path(__file__).parents[1] / "scripts/check_sources.py")
    checks = module_from_spec(script)
    script.loader.exec_module(checks)
    table = '<table><tr><td class="yellow" colspan="2">A</td></tr></table>'
    digest = checks.table_digest(table)
    assert digest and digest == checks.table_digest("navigation " + table)
    assert digest != checks.table_digest(table.replace("yellow", "blue"))
    assert digest != checks.table_digest(table.replace("2", "3"))
    assert checks.table_digest("no table here") is None

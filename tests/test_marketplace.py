import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

spec = spec_from_file_location("marketplace", Path(__file__).parents[1] / "scripts" / "marketplace.py")
cms = module_from_spec(spec)
spec.loader.exec_module(cms)


def test_checked_in_marketplace_data():
    data = json.loads(cms.SNAPSHOT.read_text())
    plans = json.loads((cms.DATA / "plans.json").read_text())
    assert cms.validate(data, plans) == data["audit"]
    assert data["audit"]["examples"] == 705
    assert data["audit"]["2027"]["typeMatched"] == 23
    assert data["units"]["2027"]["87718-WA-EPO"]["survey"]["completed"] == 136


@pytest.mark.parametrize("field", ["visits", "deductible", "example", "rating", "survey"])
def test_snapshot_rejects_mismatches(field):
    data = json.loads(cms.SNAPSHOT.read_text())
    plans = json.loads((cms.DATA / "plans.json").read_text())
    entry = data["examples"]["49831WA1940004-06"]
    if field == "visits":
        entry["visits"]["pt"] = 30
    if field == "deductible":
        entry["limits"]["deductible"][0] = 999
    if field == "example":
        entry["cases"]["diabetes"][1] += 100
    if field == "rating":
        data["units"]["2027"]["87718-WA-EPO"]["ratings"][0] = 0
    if field == "survey":
        data["units"]["2027"]["87718-WA-EPO"]["survey"]["year"] = 2027
    with pytest.raises(ValueError):
        cms.validate(data, plans)


def test_reporting_unit_is_scoped_by_issuer_state_and_type():
    units = {"12345-WA-HMO", "12345-WA-EPO", "12345-OR-HMO"}
    assert cms.match_unit(units, "12345WA0010010", None) is None
    assert cms.match_unit(units, "12345WA0010010", "EPO") == "12345-WA-EPO"
    assert cms.match_unit(units, "12345WA0010010", "PPO") is None
    assert cms.stars("CSR-I") is None and cms.stars("NG") is None


def test_all_county_marketplace_slices():
    audit = cms.counties(check=True)
    assert audit["variants"] == 319
    assert audit["2027"]["typeMatched"] == 42
    assert audit["2026"]["rated"] == 75

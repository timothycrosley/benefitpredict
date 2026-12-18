import json
from pathlib import Path

import pytest

from benefitpredict.regions.wa import wa_data_root
from benefitpredict.regions.wa.state_benefits import DATA, build

FILINGS = json.loads((DATA / "filings.json").read_text())
SNAPSHOT = json.loads((DATA / "benefits.json").read_text())
KING = json.loads((wa_data_root() / "king/data/plans.json").read_text())["2027"]
PLANS = SNAPSHOT["plans"]
DESIGNS = SNAPSHOT["designs"]


def test_every_county_product_has_a_reviewed_design():
    assert build(FILINGS) == SNAPSHOT
    assert len(PLANS) == 81
    assert set(PLANS) == {p["id"] for market in FILINGS["counties"].values() for p in market}
    for market in FILINGS["counties"].values():
        for plan in market:
            info = PLANS[plan["id"]]
            assert info["status"] in ("standard", "plan")
            assert info["source"].startswith("https://")
            design = DESIGNS[info["design"]]
            assert 0 <= design["deductible"] <= design["oop_max"]
            assert set(design["rules"]).isdisjoint(design.get("missingRows", []))
            assert {"pcp", "specialist", "mental", "urgent", "lab", "imaging", "surgery", "facility",
                    "er", "rx1"} <= design["rules"].keys()


def test_established_plan_ids_match_existing_designs():
    for plan in KING["plans"]:
        info = PLANS[plan["id"]]
        assert info["design"] == plan["design"]
        assert info["hsa"] == bool(plan.get("hsa"))
        assert info.get("csr") == plan.get("csr")
    for key, design in KING["designs"].items():
        assert DESIGNS[key] == design


def test_additional_plan_sources_and_high_impact_differences():
    new_ids = set(PLANS) - {p["id"] for p in KING["plans"]}
    assert len(new_ids) == 29
    assert all(PLANS[pid]["status"] == "plan" for pid in new_ids)
    for pid in new_ids:
        if pid.startswith("23371"):
            assert f"/nw/individual-family/2027/{pid}-01-" in PLANS[pid]["source"]
    assert DESIGNS["38498WA0320003"]["rules"]["specialist"] == {"copay": 110, "ded": True}
    assert DESIGNS["38498WA0320001"]["rules"]["specialist"] == {"copay": 60, "ded": False}
    assert DESIGNS["23371WA1780004"]["rules"]["pcp"] == {"copay": 0, "ded": True}
    assert DESIGNS["23371WA1780003"]["rules"]["pcp"] == {"copay": 75, "ded": False}
    assert DESIGNS["23371WA1760003"]["rules"]["facility"]["copay"] == 350
    assert PLANS["71281WA1360003"]["source"].endswith("#page=10")
    assert PLANS["71281WA1360021"]["source"].endswith("#page=8")
    assert DESIGNS["71281WA1360021"]["first"][0]["count"] == 4


def test_cannot_infer_benefits_from_an_unverified_plan_or_different_year():
    plan = dict(id="99999WA9999999", carrier="example", standard=False, metal="Bronze", name="Cascade Bronze")
    snapshot = {"year": 2027, "counties": {"Adams": [plan]}}
    assert build(snapshot)["plans"][plan["id"]]["design"] is None
    with pytest.raises(ValueError, match="2027 only"):
        build({**snapshot, "year": 2026})
    snapshot["counties"]["Clark"] = [{**plan, "metal": "Gold"}]
    with pytest.raises(ValueError, match="Conflicting identity"):
        build(snapshot)

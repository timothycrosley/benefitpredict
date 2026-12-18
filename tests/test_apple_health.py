import copy
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
spec = spec_from_file_location("apple_health", ROOT / "scripts" / "apple_health.py")
source = module_from_spec(spec)
spec.loader.exec_module(source)
DATA = json.loads((ROOT / "scripts" / "apple_health.json").read_text())


def test_reviewed_data_builds_the_published_copy():
    out = source.build(DATA, source.wa_counties())
    assert len(out["counties"]) == 39
    published = json.loads((ROOT / "site" / "wa" / "apple-health" / "data" / "plans.json").read_text())
    assert published == json.loads(json.dumps(out))


@pytest.mark.parametrize("change", [
    lambda d: d["regions"][0]["counties"].append("King"),
    lambda d: d["regions"][0]["counties"].pop(),
    lambda d: d["extras"]["cc"][0].update(sources=[]),
    lambda d: d["extras"]["cc"][0].update(sources=["missing"]),
    lambda d: d["priorAuth"]["imaging"].pop("uhc"),
    lambda d: d["priorAuth"]["imaging"]["uhc"].update(status="maybe"),
    lambda d: d["sources"]["uhc-pa"].update(date="soon"),
    lambda d: d["sources"]["uhc-pa"].update(url="http://example.com"),
    lambda d: d["plans"][0].update(directory="http://example.com"),
    lambda d: d["plans"][0].update(directorySource="missing"),
    lambda d: d["rewards"].pop("cc"),
    lambda d: d["rewards"]["cc"].update(sources=["missing"]),
    lambda d: d["rewards"]["cc"].update(yearly=-5),
    lambda d: d["costs"]["kids"]["tiers"].reverse(),
    lambda d: d["costs"].update(sources=[]),
    lambda d: d["itemHelp"]["breast_pump"]["plans"]["molina"].update(sources=["missing"]),
    lambda d: d["itemHelp"]["breast_pump"]["plans"]["molina"].update(sources=[]),
    lambda d: d["itemHelp"]["equipment"]["items"].append("cgm"),
    lambda d: d["itemHelp"]["breast_pump"]["plans"]["molina"]["links"][0].update(url="http://example.com"),
    lambda d: d["itemHelp"]["breast_pump"]["plans"].update(acme={"detail": "x", "source": "hca-preg"}),
])
def test_incomplete_or_unsourced_entries_stop_the_build(change):
    data = copy.deepcopy(DATA)
    change(data)
    with pytest.raises(ValueError):
        source.build(data, source.wa_counties())


pdl_spec = spec_from_file_location("apple_health_pdl", ROOT / "scripts" / "apple_health_pdl.py")
pdl = module_from_spec(pdl_spec)
pdl_spec.loader.exec_module(pdl)


def product(**values):
    row = {key: "" for key in pdl.COLUMNS}
    row.update(id="00000000001", label="TESTDRUG", generic="TESTDRUG", kind="G", included="Y", coverage="CP", pa="N",
               **{"class": "ANTIBIOTICS : TEST"})
    row.update(values)
    return row


@pytest.mark.parametrize("values, code", [
    ({}, "c"),
    ({"pa": "Y"}, "p"),
    ({"pa": "C"}, "p"),
    ({"coverage": "NC", "reason": "OTCS"}, "n"),
    ({"coverage": "CM", "medicalPa": "P"}, "d"),
    ({"coverage": "CM", "medicalPa": "Y"}, "p"),
    ({"coverage": ""}, "d"),
    ({"included": "N", "coverage": "CA"}, "c"),
])
def test_pdl_product_status(values, code):
    assert pdl.product_status(product(**values))[0] == code


def test_pdl_summary_merges_versions_and_skips_compounding_ingredients():
    rows = [product(), product(id="2", pa="Y"), product(id="3", label="STRIPS", kind="N", included="N", coverage="CA"),
            product(id="4", label="POWDER", **{"class": "BULK CHEMICALS :"})]
    out, by_id = pdl.summarize(rows, "December 12, 2026")
    items = {item[0]: item for item in out["items"]}
    assert items["Testdrug"][3] == "v"
    assert items["Strips"][3] == "c" and "s" in items["Strips"][4] and "x" in items["Strips"][4]
    assert "Powder" not in items
    assert out["classes"][items["Testdrug"][2]] == "Antibiotics · Test"


def test_published_pdl_summary_is_well_formed():
    out = json.loads((ROOT / "site" / "wa" / "apple-health" / "data" / "pdl.json").read_text())
    assert out["source"].startswith("https://www.hca.wa.gov/")
    assert len(out["items"]) > 10000
    assert {item[3] for item in out["items"]} <= set(pdl.STATUSES)
    assert all(-1 <= item[1] < len(out["generics"]) and item[2] < len(out["classes"]) for item in out["items"])
    assert sum(1 for status, _ in out["curated"].values() if status in "cpn") > 200

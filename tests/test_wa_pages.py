import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
try:
    from scripts.wa_pages import ROOT, COUNTIES, page, slug
    from scripts.wa_report import report
finally:
    sys.path.pop(0)


def test_routes_and_county_inventory_are_current():
    assert (ROOT / "index.html").read_text() == page()
    assert Path("docs/wa-coverage.md").read_text() == "\n".join(report()) + "\n"
    for name in COUNTIES:
        path = ROOT / slug(name) / "index.html"
        assert f'./{slug(name)}/' in page()
        if name == "King":
            assert 'id="calculator"' in path.read_text()
        else:
            assert path.read_text() == page(name)


from benefitpredict.regions.wa import wa_data_root


def test_facilities_are_local_and_partial_lists_are_allowed():
    listings = json.loads((wa_data_root() / "data/places.json").read_text())["counties"]
    assert set(listings) == COUNTIES.keys()
    hospitals = set()
    for rows in listings.values():
        for r in rows:
            assert r["name"] and r["city"] and len(r["zip"]) == 5
            if "ccn" in r:
                assert r["ccn"] not in hospitals
                hospitals.add(r["ccn"])
                assert r["stars"] is None or 1 <= r["stars"] <= 5
    assert len(hospitals) >= 90

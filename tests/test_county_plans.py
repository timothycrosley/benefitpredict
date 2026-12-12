import json
from pathlib import Path

from benefitpredict.regions.wa import county_plans, state_filings
from benefitpredict.regions.wa.king import benefits
from benefitpredict.regions.wa.king.druglists import list_for
from benefitpredict.regions.wa.king.filings import marketplace_filings


def test_full_county_catalogs_match_local_filings_and_designs():
    years = {2026: county_plans.historical(False, Path(".")),
             2027: json.loads(state_filings.OUTPUT.read_text())["counties"]}
    for year, counties in years.items():
        assert set(counties) == set(state_filings.COUNTIES)
        assert sum(map(len, counties.values())) == {2026: 1207, 2027: 1194}[year]
        king = [{k: v for k, v in row.items() if k != "source"} for row in counties["King"]]
        assert king == marketplace_filings(year)
        for name, filings in counties.items():
            if name == "King":
                continue
            folder = county_plans.ROOT / name.lower().replace(" ", "-") / "data"
            book = json.loads((folder / "plans.json").read_text())[str(year)]
            assert book == county_plans.county_book(filings, year)
            designs = book["designs"]
            used = {"silver73", "silver87", "silver94"}
            for plan, filed in zip(book["plans"], filings, strict=True):
                assert all(plan[k] == filed[k] for k in ("id", "metal", "standard", "carrier", "premiums"))
                assert len(plan["premiums"]) == 51
                assert plan["drugs"] == f"{list_for(filed)}@{year}"
                assert "insurance.wa.gov/sites/default/" not in plan.get("source", "")
                used.add(plan["design"])
                if plan.get("csr") == "limits":
                    used.update(f"{plan['design']}-{suffix}" for suffix in (73, 87, 94))
                if plan["metal"] == "Bronze":
                    assert plan["hsa"]
            assert used == set(designs)
            for design in designs.values():
                assert set(design["rules"]) == set(benefits.ROWS)
                assert set(design.get("missingRows", [])) <= set(design.get("assumed", []))
                assert design["source"].startswith("https://")


def test_clark_sources_and_year_specific_deductibles():
    data = json.loads((county_plans.ROOT / "clark/data/plans.json").read_text())
    old, current = data["2026"]["designs"], data["2027"]["designs"]
    assert old["71281WA1360018"]["family"]["perPersonDeductible"] == 8300
    assert old["23371WA1760002-87"]["deductible"] == 300
    assert old["23371WA1760002-87"]["rules"]["pcp"]["copay"] == 10
    assert old["23371WA1760001"]["deductible"] == 1750
    assert current["23371WA1760001"]["deductible"] == 2000
    assert current["71281WA1360021"]["source"].endswith("#page=8")
    assert current["71281WA1360003"]["source"].endswith("#page=10")



def test_lifewise_verified_rows_and_booklets():
    data = json.loads((county_plans.ROOT / "adams/data/plans.json").read_text())["2027"]
    gold = data["designs"]["38498WA0320001"]
    assert gold["rules"]["allergy"] == benefits.rule("30%*")
    assert gold["rules"]["acupuncture"] == benefits.rule("$60")
    assert gold["assumed"] == ["virtual"]
    for plan in data["plans"]:
        if plan["carrier"] == "lifewise":
            assert "Medical%20Booklet" in plan["source"]
            assert "SBC" in plan["summary"]

"""Public entry points and scope of the cost estimator."""

import json
import re
from pathlib import Path

from benefitpredict.regions.wa.state_filings import COUNTIES
from scripts.national_home import directory, overview, tiles, version_assets
from scripts.wa_pages import slug as wa_county_slug

SITE = Path("site")


def test_state_links_and_descriptions():
    html = (SITE / "index.html").read_text()
    assert directory(Path("docs/us-coverage.md").read_text()) in html
    assert html.count("<li data-code=") == 51
    for code, (name, _) in json.loads(
        (SITE / "us/data/states.json").read_text()
    ).items():
        url = f"./{code.lower()}/"
        assert f'<a href="{url}"><strong>{name}</strong><span>' in html
    assert "data unavailable" not in html.lower()
    assert "2026 plans for reference" in html


def test_public_pages_are_estimators():
    for file in SITE.rglob("*.html"):
        html = file.read_text()
        assert not re.search(
            r"\b(top pick|best for you|you should|we suggest|recommended|consider|save money)\b",
            html,
            re.IGNORECASE,
        ), file
        assert 'data-guide="preventive"' not in html
        assert 'data-mode="save"' not in html
    for path in ["us/index.html", "wa/king/app.js", "wa/county.js"]:
        text = (SITE / path).read_text()
        assert "ⓘ" in text and "network fit" in text and "plan quality" in text


def test_state_map_and_totals():
    report = Path("docs/us-coverage.md").read_text()
    html = (SITE / "index.html").read_text()
    assert overview(report) in html
    assert tiles(report) in html
    for code in json.loads((SITE / "us/data/states.json").read_text()):
        url = f"./{code.lower()}/"
        assert tiles(report).count(f'href="{url}"') == 1


def test_homepage_pricing_snapshot():
    pricing = Path("docs/pricing-breadth.md").read_text()
    html = overview(Path("docs/us-coverage.md").read_text())
    total = re.search(r"contain ([0-9,]+) distinct codes", pricing)[1]
    linked, plans = re.search(r"([0-9,]+) of ([0-9,]+) listed 2027 plan IDs", pricing).groups()
    assert f"Of {plans} listed 2027 plans, {linked} have at least one local price" in html
    assert f"Marketplace downloads contain {total} distinct billing codes" in html
    assert "Searchable billing codes</dt><dd>20,319</dd>" in html
    assert "County areas with prices</dt><dd>2,542</dd>" in html
    indexed, excluded = re.search(r"explorer includes ([0-9,]+) of those\. The other ([0-9,]+)", html).groups()
    assert int(indexed.replace(",", "")) + int(excluded.replace(",", "")) == int(total.replace(",", ""))


def test_cost_estimates_avoid_promises():
    county_slugs = {wa_county_slug(name) for name in COUNTIES}
    counties = [p for p in (SITE / "wa").glob("*/index.html") if p.parent.name in county_slugs]
    assert len(counties) == 39
    for path in [*counties, SITE / "us/index.html"]:
        assert "/app/entry.js?v=" in path.read_text(), path
    assert "What could care cost?" in (SITE / "app/application.js").read_text()
    for path in [
        SITE / "index.html",
        Path("scripts/preview.cjs"),
        SITE / "wa/king/app.js",
        *sorted((SITE / "app").glob("*.js")),
        *list((SITE / "us").glob("*.js")),
        *list((SITE / "us").glob("*.mjs")),
        *counties,
    ]:
        assert not re.search(
            r"\b(what (will|would) .*?cost\?|you(['’](d|ll))? (owe|pay)\b|video saves\b)",
            path.read_text(),
            re.IGNORECASE,
        ), path


def test_every_page_credits_the_author_without_game_promotions():
    expected = None
    for path in sorted(SITE.rglob("*.html")):
        html = path.read_text()
        assert "pnw.kids" not in html.lower(), path
        assert "educational games" not in html.lower(), path
        footer = re.search(r"<footer\b[^>]*>(.*?)</footer>", html, re.DOTALL)
        assert footer, path
        notes = re.findall(r'<p class="project-credit">(.*?)</p>', footer[1], re.DOTALL)
        assert len(notes) == 1, path
        expected = expected or notes[0]
        assert notes[0] == expected, path
    assert 'href="https://timothycrosley.com"' in expected
    assert 'href="https://github.com/timothycrosley/benefitpredict/fork"' in expected


def test_source_suggestions_use_the_public_issue_form():
    template = Path(".github/ISSUE_TEMPLATE/data-source.yml")
    assert template.is_file()
    target = f"https://github.com/timothycrosley/benefitpredict/issues/new?template={template.name}"
    for page in (SITE / "index.html", SITE / "sources/index.html"):
        assert f'href="{target}"' in page.read_text()


def test_national_assets_match_markup():
    calculator = SITE / "us/index.html"
    assert version_assets(calculator) == calculator.read_text(), (
        "Run python3 scripts/national_home.py"
    )


def test_local_state_landscapes():
    from xml.etree import ElementTree

    from scripts.state_art import SCENES, landscape

    states = set(json.loads((SITE / "us/data/states.json").read_bytes())) - {"WA"}
    assert states == set(SCENES)
    drawings = set()
    for state in states:
        drawing = (SITE / "us/landscapes" / f"{state}.svg").read_text()
        assert drawing == landscape(state)
        assert len(drawing.encode()) <= 12000
        svg = ElementTree.fromstring(drawing)
        ids = {node.get("id") for node in svg.iter() if node.get("id")}
        for node in svg.iter():
            if node.get("href"):
                assert node.get("href") in {"#" + key for key in ids}
        drawings.add(drawing)
    assert len(drawings) == len(states)


def test_national_basemap_coverage():
    folders = SITE / "us"
    layers = folders / "basemaps"
    names = {p.name for p in layers.glob("?????.json")}
    assert names == {p.name for p in (folders / "places").glob("?????.json")}
    assert {p.name for p in (folders / "prices/maps").glob("?????.json")} <= names
    sf = json.loads((layers / "06075.json").read_bytes())
    assert sf["county"] and sf["highways"] and sf["roads"]
    assert any(town[0] == "San Francisco" for town in sf["towns"])
    assert json.loads((layers / "09001.json").read_bytes())["county"]


def test_local_county_entry_points():
    for state in json.loads((SITE / "us/data/states.json").read_bytes()):
        root = SITE / state.lower()
        # Each market owns one non-county route for its shared AI guide.
        guide = root / "ai" / "index.html"
        assert f'href="/{state.lower()}/llms.txt"' in guide.read_text()
        assert (root / "llms.txt").is_file()
        if state == "WA":
            continue
        assert f'data-state="{state}"' in (root / "index.html").read_text()
        areas = json.loads((SITE / f"us/data/{state}.json").read_bytes())
        entries = [
            re.search(r'data-county="(\d{5})"', path.read_text())[1]
            for path in root.glob("*/index.html")
            if path != guide
        ]
        assert sorted(entries) == sorted(areas)

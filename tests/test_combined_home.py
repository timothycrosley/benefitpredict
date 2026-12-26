"""Cross-check the public coverage totals without requiring the private datasets."""

import json
import re
from html import unescape
from pathlib import Path

from scripts.national_home import combined

SITE = Path("site")
METRICS = {
    "plans": "2027 Marketplace plans",
    "listings": "2027 county listings",
    "priced": "Listings with prices",
    "services": "Plan, county and service matches",
}


def test_homepage_coverage_totals():
    rows = combined()
    html = (SITE / "index.html").read_text()
    markets = json.loads((SITE / "us/data/states.json").read_text())
    assert len(rows) == 51 and rows.keys() == markets.keys()
    for code, row in rows.items():
        assert all(type(row[key]) is int for key in METRICS), code
        assert 0 <= row["plans"] <= row["listings"], code
        assert 0 <= row["priced"] <= row["listings"], code
        assert row["priced"] <= row["services"] <= 256 * row["priced"], code
    for field, title in METRICS.items():
        total = sum(row[field] for row in rows.values())
        assert html.count(f"<dt>{title}</dt><dd>{total:,}</dd>") == 1


def test_maps_and_state_pages_match_public_coverage():
    rows = combined()
    home = (SITE / "index.html").read_text()
    linked = json.loads(Path("scripts/care_release.json").read_bytes())["stats"]["markets"]
    assert set(re.findall(r'<li data-code="([A-Z]{2})" data-historical-prices>', home)) == rows.keys() - set(linked)
    state = (SITE / "us/index.html").read_text()
    payloads = re.findall(
        r'<script\b[^>]*\bid="coverageCounts"[^>]*>(.*?)</script>', state, re.S
    )
    assert len(payloads) == 1
    summaries = json.loads(payloads[0])
    assert summaries.keys() == rows.keys()
    for code, row in rows.items():
        entries = re.findall(rf'<li data-code="{code}"[^>]*>(.*?)</li>', home, re.S)
        tiles = re.findall(rf'aria-label="([^"]+)">{code}</a>', home)
        assert len(entries) == len(tiles) == 1, code
        if row["plans"]:
            for key in METRICS:
                if row[key]:
                    assert f"{row[key]:,}" in summaries[code], (code, key)
            assert f'{row["plans"]:,} plans · 2027' in tiles[0], code
            assert (
                f'2027 · {row["plans"]:,} plans · {row["listings"]:,} county listings'
                in entries[0]
            ), code
        else:
            assert "2026 plans for reference" in entries[0], code
            assert "2026" in tiles[0] and "2026" in summaries[code], code
    wa = (SITE / "wa/index.html").read_text()
    markers = re.findall(
        r"<!-- combined-coverage -->(.*?)<!-- /combined-coverage -->", wa, re.S
    )
    assert len(markers) == 1
    assert unescape(re.sub(r"<[^>]*>", "", markers[0])).strip() == summaries["WA"]


def test_december_additions_are_deduplicated():
    # Independent counts from the union of plans.parquet and listings.parquet
    # for 2027. A future revision gets its own counts via the tests above.
    revision = "d2706279edc1c735da89b65e2ae597efb10a4ea33aa2f475ff3f9450a8a81bd4"
    if revision not in (SITE / "us/additions.mjs").read_text():
        return
    rows = combined()
    expected = {
        "plans": 5_384 + 576,
        "listings": 124_887 + 14_807,
        "priced": 57_222 + 3_950,
        "services": 4_966_725 + 101_195 + 11_817,
    }
    for field, total in expected.items():
        assert sum(row[field] for row in rows.values()) == total
    # PA and NY gained county listings for existing plan IDs. Maine's 69
    # reference plans must stay out of all 2027 totals.
    for code, counts in {
        "CT": (22, 176),
        "IL": (215, 2_126),
        "KY": (36, 4_056),
        "MA": (12, 84),
        "ME": (0, 0),
        "MN": (193, 2_640),
        "NM": (28, 812),
        "NY": (236, 4_473 + 40),
        "PA": (326, 3_842 + 36),
        "VA": (70, 4_837),
        "WA": (81, 1_194),
    }.items():
        assert (rows[code]["plans"], rows[code]["listings"]) == counts, code


def test_reject_mismatched_coverage_and_stale_state_markup(tmp_path, monkeypatch):
    import pytest
    from scripts import national_home as home

    data = home.snapshot()
    for field in ("parent", "version"):
        with pytest.raises(ValueError, match="Regenerate coverage"):
            home.validate(dict(data, **{field: "old"}))
    with pytest.raises(ValueError, match="Missing coverage"):
        home.validate(dict(data, states={}))

    for path in ("us/index.html", "wa/index.html", "us/data/states.json"):
        output = tmp_path / "site" / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes((SITE / path).read_bytes())
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/us-coverage.md").write_bytes(Path("docs/us-coverage.md").read_bytes())
    monkeypatch.setattr(home, "ROOT", tmp_path)
    data["states"]["IL"]["listings"] += 1
    monkeypatch.setattr(home, "snapshot", lambda: data)
    with pytest.raises(ValueError, match="Stale"):
        home.update_states(check=True)
    home.update_states()
    home.update_states(check=True)
    assert f'{data["states"]["IL"]["listings"]:,} county listings' in (
        tmp_path / "site/us/index.html"
    ).read_text()

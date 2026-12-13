"""Public entry points and scope of the cost estimator."""

import json
import re
from pathlib import Path

from scripts.national_home import directory

SITE = Path("site")


def test_state_links_and_descriptions():
    html = (SITE / "index.html").read_text()
    assert directory(Path("docs/us-coverage.md").read_text()) in html
    assert html.count("<li data-code=") == 51
    for code, (name, _) in json.loads(
        (SITE / "us/data/states.json").read_text()
    ).items():
        url = "./wa/" if code == "WA" else "./us/#" + code
        assert f'<a href="{url}"><strong>{name}</strong><span>' in html
    assert "data unavailable" not in html.lower()
    assert "2026 plan comparison" in html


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

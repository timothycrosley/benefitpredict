from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

spec = spec_from_file_location("community", Path(__file__).parents[1] / "scripts/community.py")
community = module_from_spec(spec)
spec.loader.exec_module(community)


def test_policy_links_are_state_files_only():
    page = """<tr><td>A &amp; B</td><td><a href="/sites/a.pdf">Charity Care</a>
    <tr><td>C</td><td><a href="https://other.site/file.pdf">Charity Care</a>"""
    assert community.policies(page) == {"A & B": "https://doh.wa.gov/sites/a.pdf"}


def test_tiers_reject_duplicates_and_reversed_columns(monkeypatch):
    def parse(left, right):
        table = f"Title\n\nLicense No.            License No.\n{left:<23}{right}\nDOH 346-149 November 2025"
        monkeypatch.setattr(community.subprocess, "check_output", lambda *a, **kw: table)
        return community.tiers("fixture.pdf")
    assert parse("131 Hospital", "204 Center") == ("November 2025", {131: 1, 204: 2})
    with pytest.raises(ValueError, match="Duplicate"):
        parse("131 Hospital", "131 Center")
    with pytest.raises(ValueError, match="layout"):
        parse("204 Center", "131 Hospital")

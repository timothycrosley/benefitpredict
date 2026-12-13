from pathlib import Path
from types import SimpleNamespace

from typer.testing import CliRunner

from benefitpredict.cli import app
from benefitpredict.regions import DEFAULT_REGION, REGIONS, Region


def test_default_market_reachable_from_homepage():
    region = REGIONS[DEFAULT_REGION]
    root = Path("site")
    state, county = region.slug.split("/")
    assert f'href="./{state}/"' in (root / "index.html").read_text()
    assert f'href="./{county}/"' in (root / state / "index.html").read_text()
    assert (region.output() / "index.html").is_file()
    assert region.module("filings").filings_path(2027).is_file()


def test_region_controls_output_and_module(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setitem(REGIONS, "or/test", Region("or/test", "Test County, OR"))

    def load(name):
        return SimpleNamespace(refresh=lambda out, log: calls.append((name, out)))

    monkeypatch.setattr("benefitpredict.regions.import_module", load)
    args = ["refresh-areas", "--region", "or/test"]
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 0
    assert runner.invoke(app, args + ["--out", str(tmp_path)]).exit_code == 0
    assert calls == [("benefitpredict.regions.or.test.areas", Path("site/or/test")),
                     ("benefitpredict.regions.or.test.areas", tmp_path)]


def test_unknown_region_rejected_before_download():
    result = CliRunner().invoke(app, ["build-site", "--region", "../wa/king"])
    assert result.exit_code == 2
    assert "supported region" in result.output

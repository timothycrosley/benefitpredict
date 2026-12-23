from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts import us_static_r2 as split


@pytest.fixture
def candidate():
    build = Path("build")
    build.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=build) as directory:
        site = Path(directory) / "source"
        output = Path(directory) / "candidate"
        for name in (
            "basemaps/06037.json", "places/06037/index.json", "places/groups.mjs",
            "rx/2027/RI.json", "rx/tiers.mjs", "prices/index.json", "data/states.json",
        ):
            target = site / "us" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"{}")
        (site / "us/index.html").write_bytes(split.BODY)
        version, raw = split.manifest(site)
        split.stage(site, output, version, raw)
        yield site, output, version, raw


def test_split_keeps_modules_and_legacy_prices(candidate):
    site, output, version, raw = candidate
    split.verify(*candidate)
    assert (site / "us/index.html").read_bytes() == split.BODY
    pages = output / "pages/us"
    assert version in (pages / "index.html").read_text()
    for name in ["places/groups.mjs", "rx/tiers.mjs", "prices/index.json", "data/states.json"]:
        assert (pages / name).is_file()
    assert not (pages / "rx/2027/RI.json").exists()
    with pytest.raises(FileExistsError):
        split.stage(site, output, version, raw)


@pytest.mark.parametrize("problem", ["rebundled", "missing", "corrupt", "wrong-pin", "manifest"])
def test_split_rejects_drift(candidate, problem):
    _, output, version, _ = candidate
    pages = output / "pages/us"
    release = output / "r2/releases" / version
    if problem == "rebundled":
        (pages / "places/06037.json").write_bytes(b"{}")
    elif problem == "missing":
        (release / "us/basemaps/06037.json").unlink()
    elif problem == "corrupt":
        (release / "us/rx/2027/RI.json").write_bytes(b"[]")
    elif problem == "wrong-pin":
        (pages / "index.html").write_bytes(split.BODY)
    else:
        (release / "manifest.json").write_bytes(b"{}")
    with pytest.raises(ValueError):
        split.verify(*candidate)

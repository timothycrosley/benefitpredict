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
            "rx/2027/RI.json", "rx/products.json", "rx/tiers.mjs", "prices/index.json", "data/states.json", "data/RI.json",
        ):
            target = site / "us" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"{}")
        (site / "index.html").write_bytes(b"<body>")
        (site / "us/index.html").write_bytes(split.BODY)
        (site / "wa/king").mkdir(parents=True)
        (site / "wa/king/index.html").write_bytes(b'<body id="home" data-county="King">')
        version, raw = split.manifest(site)
        split.stage(site, output, version, raw)
        yield site, output, version, raw


def test_split_keeps_modules_and_legacy_prices(candidate):
    site, output, version, raw = candidate
    split.verify(*candidate)
    assert (site / "us/index.html").read_bytes() == split.BODY
    pages = output / "pages/us"
    assert version in (pages / "index.html").read_text()
    assert version in (pages.parent / "index.html").read_text()
    county = (pages.parent / "wa/king/index.html").read_text()
    assert f'data-us-release="{version}"' in county
    assert 'data-county="King"' in county
    assert not (pages / "rx/products.json").exists()
    assert (output / "r2/releases" / version / "us/rx/products.json").is_file()
    for name in ["places/groups.mjs", "rx/tiers.mjs", "data/states.json"]:
        assert (pages / name).is_file()
    for name in ["rx/2027/RI.json", "prices/index.json", "data/RI.json"]:
        assert not (pages / name).exists()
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


def test_publish_resumes_without_replacing_existing_keys(candidate, monkeypatch):
    from io import BytesIO
    from unittest.mock import Mock
    from scripts import us_static_publish as publisher

    site, output, version, raw = candidate
    monkeypatch.setattr(split, "BUILD", output.parent)
    monkeypatch.setattr(split, "SITE", site)
    monkeypatch.setattr(split.check_pages, "check", lambda root: None)
    prefix = f"releases/{version}/"
    stored = {prefix + "us/data/RI.json": b"{}"}
    storage = Mock()
    monkeypatch.setattr(publisher.r2_publish, "client", lambda: storage)
    storage.get_paginator.return_value.paginate.side_effect = lambda **kwargs: [
        {"Contents": [{"Key": key} for key in stored]}
    ]

    def save(**kwargs):
        assert kwargs["IfNoneMatch"] == "*"
        assert kwargs["Key"] not in stored
        stored[kwargs["Key"]] = kwargs["Body"]

    def get(**kwargs):
        return {
            "Body": BytesIO(stored[kwargs["Key"]]),
            "ContentType": "application/json",
            "CacheControl": "public, max-age=31536000, immutable",
        }

    storage.put_object.side_effect = save
    storage.get_object.side_effect = get
    stored[prefix + "us/data/RI.json"] = b"[]"
    with pytest.raises(ValueError, match="Content mismatch"):
        publisher.publish(output.name, True)
    assert prefix + "manifest.json" not in stored
    stored[prefix + "us/data/RI.json"] = b"{}"
    publisher.publish(output.name, True)
    assert list(stored)[-1] == prefix + "manifest.json"
    assert stored[prefix + "manifest.json"] == raw
    storage.put_object.reset_mock()
    publisher.publish(output.name, False)
    storage.put_object.assert_not_called()


@pytest.mark.parametrize("problem", [None, "cache", "cors", "body", "type", "redirect"])
def test_deploy_requires_published_release(candidate, monkeypatch, problem):
    from email.message import Message
    from io import BytesIO

    _, _, version, raw = candidate
    response = BytesIO(b"{}" if problem == "body" else raw)
    response.url = f"https://data.benefitpredict.org/releases/{version}/manifest.json"
    if problem == "redirect":
        response.url += "/other"
    response.headers = Message()
    response.headers["Content-Type"] = "text/html" if problem == "type" else "application/json"
    if problem != "cors":
        response.headers["Access-Control-Allow-Origin"] = "https://benefitpredict.org"
    if problem != "cache":
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    monkeypatch.setattr(split.urllib.request, "urlopen", lambda *args, **kwargs: response)
    if problem:
        with pytest.raises(ValueError, match="manifest mismatch"):
            split.check_public(version, raw)
    else:
        split.check_public(version, raw)

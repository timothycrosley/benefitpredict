import gzip
import json
import re
from email.message import Message
from unittest.mock import MagicMock

import pytest

from scripts import rc_publish as publish


@pytest.fixture
def releases(tmp_path, monkeypatch):
    objects = {}
    requests = []

    def release(name, index):
        files = {
            "index.json.gz": gzip.compress(json.dumps(index).encode()),
            "shard.json.gz": gzip.compress(b"[]"),
        }
        summary = {"objects": 2, "bytes": sum(map(len, files.values())), "market": "US"}
        manifest = {
            "files": {k: [len(v), publish.digest(v)] for k, v in files.items()},
            "summary": summary,
        }
        raw = json.dumps(manifest).encode()
        digest = publish.digest(raw)
        prefix = f"releases/{name}-{digest}/US/"
        objects["/" + prefix + "manifest.json"] = raw
        objects.update({"/" + prefix + k: v for k, v in files.items()})
        return prefix, {"digest": digest, "summary": summary}

    provider, _ = release("workplace", {})
    home, pin = release("workplace-home", {"market": "US", "workplace": provider})
    monkeypatch.setattr(publish, "ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/workplace_release.json").write_text(json.dumps(pin))
    (tmp_path / "site/us/workplace").mkdir(parents=True)
    (tmp_path / "site/care-pool.js").write_text("/" + home)
    (tmp_path / "site/us/workplace/data.js").write_text(
        f"https://{publish.HOST}/{provider}"
    )

    class Connection:
        def __init__(self, host, timeout):
            assert host == publish.HOST

        def request(self, method, path, headers):
            requests.append((method, path))
            body = objects.get(path, b"")
            meta = Message()
            meta["Content-Type"] = "application/json"
            meta["Cache-Control"] = "public, immutable"
            meta["Access-Control-Allow-Origin"] = "*"
            meta["Content-Length"] = str(len(body))
            if path.endswith(".gz"):
                meta["Content-Encoding"] = "gzip"
            self.response = MagicMock(
                status=200 if path in objects else 404, headers=meta
            )
            self.response.__enter__.return_value = self.response
            self.response.read.return_value = body if method == "GET" else b""

        def getresponse(self):
            return self.response

        def close(self):
            pass

    monkeypatch.setattr(publish.http.client, "HTTPSConnection", Connection)
    return objects, requests


def test_public_workplace_release(releases):
    objects, requests = releases
    publish.check_published()
    assert sorted(requests) == sorted(
        ("HEAD" if path.endswith("shard.json.gz") else "GET", path) for path in objects
    )


@pytest.mark.parametrize("prefix", ["workplace-home-", "workplace-"])
@pytest.mark.parametrize(
    "filename, error",
    [
        ("shard.json.gz", "404"),
        ("shard.json.gz", "size mismatch"),
        ("index.json.gz", "index mismatch"),
        ("manifest.json", "manifest mismatch"),
    ],
)
def test_bad_public_object_blocks_deploy(releases, prefix, filename, error):
    objects, _ = releases
    path = next(
        k
        for k in objects
        if k.startswith("/releases/" + prefix) and k.endswith(filename)
    )
    if error == "404":
        del objects[path]
    else:
        objects[path] += b"x"
    with pytest.raises(ValueError, match=error):
        publish.check_published()


def test_workplace_asset_versions():
    site = publish.ROOT / "site"
    folder = site / "us/workplace"
    sources = [*folder.glob("*.js"), folder / "index.html"]
    sources.extend(
        site / name
        for name in (
            "care-home.js",
            "care-pool.js",
            "us/household.js",
            "wa/king/app.js",
            "wa/king/ratecommons.js",
        )
    )
    links = re.compile(r"""["'](\.{1,2}/[\w./-]+\.(?:js|css))(?:\?v=([^"']+))?["']""")
    seen = set()
    for source in sources:
        for relative, version in links.findall(source.read_text()):
            target = (source.parent / relative).resolve()
            if source.parent == folder or target.parent == folder:
                assert version == publish.digest(target.read_bytes())[:10], (
                    source,
                    target,
                )
                seen.add(target)
    assert set(folder.glob("*.js")) <= seen

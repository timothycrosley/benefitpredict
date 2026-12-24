"""Exercise the release path without R2 credentials, publication or ingestion."""

import gzip
import hashlib
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duckdb
import pytest

from scripts import broad_publish, broad_verify, care_publish, care_refresh, care_ranges, national_home


@pytest.fixture
def work(monkeypatch):
    Path("build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="build") as name:
        root = Path(name).resolve()
        monkeypatch.chdir(root)
        yield root


def test_range_and_label_release_from_small_parquet(work, monkeypatch):
    # Use the real builders and a new code. Only the final network calls are stubbed.
    wa = work / "wa"
    states = work / "states"
    web = work / "public"
    for key, path in dict(WORK=work, STAGE=states, WEB=web).items():
        monkeypatch.setattr(care_refresh, key, path)
    monkeypatch.setattr(care_ranges, "ROOT", work)
    Path("site").mkdir()
    Path("site/zip-areas.txt").write_text("wa/king|King County|98101|53033\nal/test|Test|12345|01001\n")
    with duckdb.connect() as db:
        for i in range(51):
            folder = wa if i == 50 else states / f"S{i}"
            folder.mkdir(parents=True)
            county, code = ("King", "73721") if i == 50 else ("01001", "99213")
            for table, fields in {
                "plans": "2027 as year,'p' as plan_id,'local' as evidence",
                "providers": "1 provider_id,'Example' provider,'Town' city",
                "prices": f"1 provider_id,'{code}' code,[100,{200+i}] cents,'negotiated' basis,'office' as role,'local' as scope",
            }.items():
                db.execute(f"copy (select '{county}' county,'net' network,{fields}) to ? (format parquet)",
                           [str(folder / (table + ".parquet"))])
    (web / "AL").mkdir(parents=True)
    (web / "AL/index.json").write_text('{"codes":{"99213":"g"},"groups":{"g":{"name":"Visit"}}}')
    index = wa / "index.json.gz"
    index.write_bytes(gzip.compress(b'{"codes":{"73721":"a"},"groups":{"a":{"name":"Imaging"}}}'))
    Path("build/hf-wa").mkdir(parents=True)
    care_refresh.DENY.write_text('["restricted"]')
    with ZipFile(care_refresh.CMS, "w") as z:
        z.writestr("Test ASP fixture.csv", "")
    monkeypatch.setattr(care_refresh.care_labels, "SHA", care_refresh.hashfile(care_refresh.CMS))
    source = dict(bundle="a"*64, wa="wa-test", **care_refresh.wa_source(wa, index))
    pin, files, entries, raw = care_refresh.build(work / "candidate", source, wa, index)
    assert pin["version"] == "care-" + hashlib.sha256(raw).hexdigest()
    assert pin["stats"]["negotiated"] == 102
    assert pin["stats"]["linked"] == 51
    assert set(files) == set(entries) == {"US/" + n + ".json" for n in (
        "73721", "99213", "all", "LABELS", "53033/all", "01001/all")}
    assert json.loads(files["US/all.json"].read_bytes())["negotiated"]["US"]["high"] == 250
    assert json.loads(files["US/99213.json"].read_bytes())["negotiated"]["US"]["high"] == 249
    files["US/99213.json"].unlink()
    with pytest.raises(ValueError, match="file set"):
        care_publish.inventory(work / "candidate/US")


def test_refresh_skips_unchanged_and_rejects_stale_inputs(work, monkeypatch):
    body = b"unchanged"
    pin = dict(care_publish.active(), bundle=hashlib.sha256(body).hexdigest())
    monkeypatch.setattr(care_publish, "active", lambda: pin)
    monkeypatch.setattr(care_refresh, "reservation", lambda *a, **k: nullcontext(work))
    monkeypatch.setattr(broad_verify, "candidate", lambda: body)
    inputs = dict(index=pin["index"], tables=pin["tables"])
    monkeypatch.setattr(care_refresh, "ensure_input", lambda *a: None)
    monkeypatch.setattr(care_refresh, "wa_source", lambda *a: inputs)
    checked = []
    monkeypatch.setattr(care_publish, "check_public", checked.append)
    assert care_refresh.refresh(body) == pin
    assert checked == [pin]
    inputs["index"] = "stale"
    with pytest.raises(ValueError, match="Washington inputs"):
        care_refresh.refresh(body)
    with pytest.raises(ValueError, match="audit mismatch"):
        care_refresh.refresh(b"unverified")


def test_homepage_failure_blocks_final_bundle(work, monkeypatch):
    calls = []
    monkeypatch.setattr(broad_publish, "baseline", lambda: {"states": {}})
    monkeypatch.setattr(broad_publish.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(broad_publish, "client", lambda: object())
    monkeypatch.setattr(broad_publish, "put", lambda *a: calls.append("bundle"))
    monkeypatch.setattr(broad_publish, "public", lambda *a: calls.append("public"))
    monkeypatch.setattr(care_refresh, "record", lambda pin: calls.append("record"))
    monkeypatch.setattr(sys, "argv", ["broad_publish", "--upload"])

    def failed(body):
        raise ValueError("read-back mismatch")

    monkeypatch.setattr(care_refresh, "refresh", failed)
    with pytest.raises(ValueError, match="read-back mismatch"):
        broad_publish.main()
    assert not calls and not (broad_publish.REPORT / "bundle.json").exists()
    monkeypatch.setattr(care_refresh, "refresh", lambda body: calls.append("care"))
    broad_publish.main()
    assert calls == ["care", "bundle", "public", "record"]


def test_site_and_calculator_cannot_diverge():
    pin = care_publish.active()
    care_publish.check_pins(pin)
    for field in ("bundle", "wa", "version"):
        with pytest.raises(ValueError):
            care_publish.check_pins(dict(pin, **{field: "stale"}))
    stats = dict(pin["stats"], negotiated=333_123_456)
    html = national_home.render(Path("site/index.html").read_text(), dict(pin, stats=stats))
    assert "1.54 billion negotiated rates" in html


def test_readback_before_completion_and_retry(work):
    from io import BytesIO
    from unittest.mock import Mock

    path = work / "all.json"
    path.write_bytes(b"{}")
    files = {"US/all.json": path}
    entries, raw = care_publish.manifest(files, {"bundle": "example"})
    storage = Mock()
    prefix = "releases/care-example/"
    objects = {prefix + "US/all.json": b"wrong"}

    class AlreadyExists(Exception):
        response = {"ResponseMetadata": {"HTTPStatusCode": 412}}

    def put(**args):
        assert args["IfNoneMatch"] == "*"
        if args["Key"] in objects:
            raise AlreadyExists
        objects[args["Key"]] = args["Body"]

    storage.put_object.side_effect = put
    storage.get_object.side_effect = lambda **args: dict(
        Body=BytesIO(objects[args["Key"]]), ContentType="application/json", CacheControl="immutable")
    with pytest.raises(ValueError):
        care_publish.transfer(storage, "test", files, entries, raw, "care-example")
    assert list(objects) == [prefix + "US/all.json"]
    objects[prefix + "US/all.json"] = b"{}"
    for _ in range(2):
        care_publish.transfer(storage, "test", files, entries, raw, "care-example")
        assert objects[prefix + "manifest.json"] == raw


def test_wa_archive_and_export_must_match(work):
    website = work / "website"
    export = work / "hf"
    tables = export / "upload/WA"
    tables.mkdir(parents=True)
    website.mkdir()
    for name in care_refresh.TABLES:
        (tables / name).write_bytes(b"example")
    index = website / "index.json.gz"
    index.write_bytes(gzip.compress(b"{}"))
    archive = work / "WA.zip"
    with ZipFile(archive, "w") as z:
        z.write(index, index.name)
    report = dict(checks="passed", archive=care_refresh.hashfile(archive),
                  tables=care_refresh.wa_source(tables, index)["tables"])
    (export / "verify.json").write_text(json.dumps(report))
    assert care_refresh.verify_wa(website, export) == (tables, index)
    index.write_bytes(b"changed")
    with pytest.raises(ValueError, match="website changed"):
        care_refresh.verify_wa(website, export)
    (tables / "prices.parquet").write_bytes(b"changed")
    with pytest.raises(ValueError, match="export does not match"):
        care_refresh.verify_wa(website, export)


def test_missing_public_inputs_require_exact_digest(work, monkeypatch):
    from io import BytesIO

    target = work / "index.json.gz"
    digest = hashlib.sha256(b"verified").hexdigest()
    url = "https://data.benefitpredict.org/example"
    monkeypatch.setattr(care_refresh, "urlopen", lambda *a, **kw: BytesIO(b"invalid"))
    with pytest.raises(ValueError):
        care_refresh.ensure_input(target, url, digest)
    assert not target.exists()
    monkeypatch.setattr(care_refresh, "urlopen", lambda *a, **kw: BytesIO(b"verified"))
    care_refresh.ensure_input(target, url, digest)
    assert target.read_bytes() == b"verified"
    with pytest.raises(ValueError):
        care_refresh.ensure_input(target, url, "stale")
    assert target.read_bytes() == b"verified"


def test_changed_bundle_publishes_before_returning_pin(work, monkeypatch):
    body = b"verified new bundle"
    pin = care_publish.active()
    monkeypatch.setattr(care_refresh, "reservation", lambda *a, **kw: nullcontext(work))
    monkeypatch.setattr(care_refresh, "data_directory", lambda _: work)
    monkeypatch.setattr(broad_verify, "candidate", lambda: body)
    monkeypatch.setattr(care_refresh, "ensure_input", lambda *a: None)
    monkeypatch.setattr(care_refresh, "wa_source", lambda *a: dict(index=pin["index"], tables=pin["tables"]))
    Path("build/hf-wa").mkdir(parents=True)
    care_refresh.DENY.write_text('["restricted"]')
    calls = []

    def build(stage, source, wa, index):
        assert source["bundle"] == hashlib.sha256(body).hexdigest()
        assert source["wa"] == pin["wa"]
        calls.append("build")
        return dict(source, version="care-test"), {}, {}, b"manifest"

    monkeypatch.setattr(care_refresh, "build", build)
    monkeypatch.setattr(care_publish, "upload", lambda *args: calls.append(("upload", args[-1])))
    monkeypatch.setattr(care_publish, "check_public", lambda result: calls.append(("verify", result["version"])))
    assert care_refresh.refresh(body)["version"] == "care-test"
    assert calls == ["build", ("upload", "care-test"), ("verify", "care-test")]

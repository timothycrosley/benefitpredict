import csv
import hashlib

import pytest

from scripts import marketplace_cached_pages as cache
from scripts.marketplace_discovery import open_db


def fixture(tmp_path, monkeypatch, markup='<a href="/json">Directory</a>'):
    root = tmp_path / "parity20"
    root.mkdir()
    monkeypatch.setattr(cache, "CACHE", root)
    pins = {}
    rows = []
    for url, (prefix, _, _) in cache.PINS.items():
        name = f"{prefix}-{hashlib.sha256(url.encode()).hexdigest()[:16]}"
        body = ("<html>" + (markup if url == cache.OH else "") + "</html>").encode()
        digest = hashlib.sha256(body).hexdigest()
        pins[url] = (prefix, len(body), digest)
        (root / name).write_bytes(body)
        rows.append(
            [name, url, len(body), digest, "html", "issuer", "html", root / name]
        )
    monkeypatch.setattr(cache, "PINS", pins)
    with (root / "manifest.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["name", "source", "bytes", "sha256", "status", "batch", "check", "path"]
        )
        writer.writerows(rows)
    return open_db(":memory:")


def test_four_pages_offline_only(tmp_path, monkeypatch):
    db = fixture(tmp_path, monkeypatch)
    for _ in range(2):
        assert cache.replay_cached(db, tmp_path) == {
            "cached_pages": 4,
            "distinct_bodies": 2,
            "restricted_pages": 0,
            "portal_links": 1,
        }
        assert db.execute("select url,decision from page_review").fetchall() == [
            (cache.DIRECTORY, "review portal")
        ]
        for table in ("evidence", "attempts", "source", "routes"):
            assert db.execute(f"select count(*) from {table}").fetchone() == (0,)
    db.execute(
        "insert into attempts values('prior',1,?,'page',0,403,'access restriction','',null,0,0)",
        (cache.OH,),
    )
    assert cache.replay_cached(db, tmp_path)["restricted_pages"] == 1
    assert not db.execute("select 1 from page_review").fetchone()


def test_blocked_target_and_signed_links_never_saved(tmp_path, monkeypatch):
    db = fixture(
        tmp_path,
        monkeypatch,
        '<a href="/json?secret=test">Directory</a><a href="https://bad.example/json">x</a>',
    )
    assert cache.replay_cached(db, tmp_path)["portal_links"] == 0


@pytest.mark.parametrize("kind", ["tamper", "symlink", "ledger"])
def test_incomplete_or_changed_cache_fails_before_write(tmp_path, monkeypatch, kind):
    db = fixture(tmp_path, monkeypatch)
    p = next(cache.CACHE.glob("10337OH-*"))
    if kind == "tamper":
        p.write_bytes(b"!" * p.stat().st_size)
    elif kind == "symlink":
        p.rename(tmp_path / "moved")
        p.symlink_to(tmp_path / "moved")
    else:
        manifest = cache.CACHE / "manifest.csv"
        manifest.write_text(
            manifest.read_text().replace(cache.OH, "https://unknown.example")
        )
    with pytest.raises(ValueError):
        cache.replay_cached(db, tmp_path)
    assert not db.execute(
        "select 1 from sqlite_master where name='cached_page'"
    ).fetchone()

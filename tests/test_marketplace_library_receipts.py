import hashlib
import json

import pytest

from scripts.marketplace_discovery import open_db
from scripts.marketplace_library_receipts import inventory


def test_replay_and_changed_file(tmp_path):
    base = tmp_path / "md2027"
    base.mkdir()
    data = base / "guide.pdf"
    data.write_bytes(b"verified")
    record = {
        "file": data.name,
        "at": "2026-12-25T10:35:49+00:00",
        "status": 200,
        "url": "https://example.org/file?q=secret",
        "bytes": 8,
        "sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
    }
    held = dict(record, held="unsupported format", sha256="0" * 64)
    path = base / "retrieval.jsonl"
    path.write_text("\n".join(map(json.dumps, [held, record])))
    db = open_db(":memory:")
    try:
        for _ in range(2):
            inventory(db, tmp_path)
        assert db.execute("select reason from attempts order by seq").fetchall() == [
            ("unsupported format",),
            (None,),
        ]
        assert db.execute("select * from source").fetchall() == [
            ("https://example.org/file", record["sha256"])
        ]
        data.write_bytes(b"modified")
        with pytest.raises(ValueError, match="Library file changed"):
            inventory(db, tmp_path)
    finally:
        db.close()


def test_receipt_redirect_and_missing(tmp_path):
    base = tmp_path / "ca2027-test"
    base.mkdir()
    for status in (308, 404):
        (base / f"{status}.json").write_text(
            json.dumps(
                {"url": "https://example.org/test", "at": 12345, "status": status}
            )
        )
    db = open_db(":memory:")
    try:
        inventory(db, tmp_path)
        assert db.execute(
            "select status,reason from attempts order by status"
        ).fetchall() == [(308, "HTTP status"), (404, "missing file")]
        assert not db.execute("select * from source").fetchall()
    finally:
        db.close()

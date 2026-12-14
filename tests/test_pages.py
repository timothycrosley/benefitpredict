from pathlib import Path

import pytest

from scripts import check_pages


def test_frozen_snapshot_and_size_budget(tmp_path: Path, monkeypatch):
    catalog = tmp_path / "catalog.json"
    catalog.write_text("123")
    (tmp_path / "sources").mkdir()
    directory = tmp_path / "sources" / "directory.json"
    directory.write_text("1")
    monkeypatch.setattr(check_pages, "SNAPSHOT", check_pages.inventory(tmp_path)[1])
    monkeypatch.setattr(check_pages, "MAX_BYTES", 5)
    directory.write_text("12")
    check_pages.check(tmp_path)
    catalog.write_text("456")
    with pytest.raises(SystemExit, match="frozen"):
        check_pages.check(tmp_path)
    catalog.write_text("123")
    (tmp_path / "tile.pmtiles").touch()
    with pytest.raises(SystemExit, match="frozen"):
        check_pages.check(tmp_path)
    (tmp_path / "tile.pmtiles").unlink()
    directory.write_text("123")
    with pytest.raises(SystemExit, match="budget"):
        check_pages.check(tmp_path)

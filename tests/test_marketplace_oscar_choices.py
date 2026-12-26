import sqlite3

import pytest

from scripts.marketplace_oscar_choices import apply, validate, verified


def test_exact_subset():
    rows = [("P", "01001", "99213", 3)]
    entry = {"retained": [3, 1, 1], "three": [["P", "01001", "99213"]]}
    validate(rows, rows, entry)
    for actual in [[], rows + rows, [("P", "01001", "99213", 2)]]:
        with pytest.raises(ValueError, match="evidence"):
            validate(rows, actual, entry)
    for bad in [entry["three"] * 2, [["P", "01003", "99213"]]]:
        with pytest.raises(ValueError, match="floor"):
            validate(rows, rows, entry | {"three": bad})


def test_insufficient_links():
    rows = [("P", "01001", "99213", 2)]
    with pytest.raises(ValueError, match="floor"):
        validate(
            rows, rows, {"retained": [2, 1, 1], "three": [["P", "01001", "99213"]]}
        )


def test_wrong_supplement(tmp_path):
    db = sqlite3.connect(":memory:")
    assert apply(db) == {}
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="participation"):
        verified(db, tmp_path)

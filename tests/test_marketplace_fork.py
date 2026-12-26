import json
import sqlite3

import pytest

from scripts.marketplace_fork import clone


def test_clone_preserves_parent_and_requires_empty_target(tmp_path):
    source = tmp_path / "prior"
    target = tmp_path / "new"
    source.mkdir()
    target.mkdir()
    with sqlite3.connect(source / "inventory.sqlite") as db:
        db.executescript("""
            create table imported(name,version);
            create table coverage_history(at,metrics,inputs);
            insert into coverage_history values(9,'{"listings":1}','{}');
            create table current_basket(plan);
            insert into current_basket values('p');
        """)
    with pytest.raises(ValueError):
        clone(source, target)
    (source / "progress.json").write_text(
        json.dumps({"generated_at": 9, "current_basket": [{"listings": 1}]})
    )
    clone(source, target)
    with pytest.raises(FileExistsError):
        clone(source, target)
    with sqlite3.connect(target / "inventory.sqlite") as db:
        db.execute("update current_basket set plan='private'")
    with sqlite3.connect(source / "inventory.sqlite") as db:
        assert db.execute("select plan from current_basket").fetchone() == ("p",)

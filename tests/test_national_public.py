"""Offline regression checks for promotion from the private December staging repo."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from scripts import national_public_check as audit
from scripts.national_public import check_public, marketplace_configs, match


def test_each_market_table_has_a_separate_viewer_configuration():
    states = set(json.loads(Path("site/us/data/states.json").read_text())) - {"WA"}
    configs = marketplace_configs(states)
    assert len(configs) == 200
    assert {c["config_name"]: c["data_files"] for c in configs} == {
        f"{s.lower()}_{name}": f"{s}/{name}.parquet"
        for s in states
        for name in ("prices", "plans", "providers", "catalog")
    }


def remote(path, data, lfs=False):
    blob = b"blob " + str(len(data)).encode() + b"\0" + data
    return SimpleNamespace(
        rfilename=path,
        size=len(data),
        blob_id=hashlib.sha1(blob).hexdigest(),
        lfs=SimpleNamespace(sha256=hashlib.sha256(data).hexdigest()) if lfs else None,
    )


@pytest.mark.parametrize("lfs", [True, False])
def test_match_checks_content_and_size(lfs):
    item = remote("TX/plans.parquet", b"original", lfs)
    assert match(b"original", item)
    assert not match(b"replaced", item)
    item.size += 1
    assert not match(b"original", item)


def test_readback_allows_only_reviewed_files_and_preserves_wa():
    previous = {
        "README.md": remote("README.md", b"WA"),
        "WA/prices.parquet": remote("WA/prices.parquet", b"existing", True),
    }
    approved = {"README.md": b"US", "TX/plans.parquet": b"approved"}
    entries = [remote(k, v) for k, v in approved.items()]
    info = SimpleNamespace(
        private=False, gated=False, siblings=entries + [previous["WA/prices.parquet"]]
    )
    check_public(info, approved, previous)
    for flag in ("private", "gated"):
        setattr(info, flag, True)
        with pytest.raises(ValueError, match="public access"):
            check_public(info, approved, previous)
        setattr(info, flag, False)
    info.siblings.append(remote("candidates/draft", b"private"))
    with pytest.raises(ValueError, match="public inventory"):
        check_public(info, approved, previous)
    info.siblings.pop()
    info.siblings[-1] = remote("WA/prices.parquet", b"changed", True)
    with pytest.raises(ValueError, match="changed existing file"):
        check_public(info, approved, previous)
    info.siblings[1] = remote("TX/plans.parquet", b"unreviewed")
    with pytest.raises(ValueError, match="published content"):
        check_public(info, approved, previous)


def test_directory_agrees_on_market_and_position(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    directory = tmp_path / "staging" / audit.MEDICAID
    directory.mkdir(parents=True)
    row = {"state": "TX", "plans": [], "documents": {}, "unresolved_references": 0}
    (directory / "directory.json").write_text(json.dumps({"states": [row]}))
    with duckdb.connect() as db:

        def write_row(position, state):
            db.execute(
                "copy (select ? as position, ? as state, ? as directory) to ? (format parquet)",
                [
                    position,
                    state,
                    json.dumps(row),
                    str(directory / "directory.parquet"),
                ],
            )

        write_row(0, "TX")
        scan = audit.Scan(set())
        assert audit.directory_check(db, scan, {"TX"})["states"] == 1
        with pytest.raises(ValueError, match="directory join"):
            audit.directory_check(db, scan, {"TX", "DC"})
        for pos, state in [(0, "DC"), (1, "TX")]:
            write_row(pos, state)
            with pytest.raises(ValueError, match="directory index"):
                audit.directory_check(db, scan, {"TX"})

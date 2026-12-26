"""Offline queue regression tests with a temporary inventory and synthetic disclosures."""

import json
import sqlite3
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from scripts import marketplace_billing as b


@pytest.fixture
def inventory(tmp_path, monkeypatch):
    db = sqlite3.connect(tmp_path / "test.db")
    db.executescript("""
        create table asset(sha,path);
        create table source(url,sha);
        create table billing_review(sha,action,networks,markets,plans,offerings,roster_rows,priority);
        create table offering(plan,state,network,basis,name);
        create table evidence(plan,sha,basis);
        insert into offering values('12345TX0010001','TX','net','exact','Network'),
            ('12345TX0010002','TX','net2','exact','Network');
    """)
    reader = tmp_path / "reader"
    reader.write_bytes(b"synthetic")
    monkeypatch.setattr(b, "READER", reader)
    monkeypatch.setattr(b, "ROOT", tmp_path)
    monkeypatch.setattr(b, "codes", lambda: ["99213"])
    monkeypatch.setattr(b, "reservation", lambda *args: nullcontext(tmp_path))

    def make(path):
        path.mkdir(parents=True, exist_ok=True)
        return path

    monkeypatch.setattr(b, "data_directory", make)
    for index in range(5):
        asset = tmp_path / f"{index}.json"
        asset.write_text(str(index))
        sha = b.hashfile(asset)
        db.execute("insert into asset values(?,?)", (sha, str(asset)))
        db.execute("insert into source values('https://example.org/file',?)", (sha,))
        db.execute(
            "insert into billing_review values(?,'review typed roster',?,'TX',2,100,300,?)",
            (sha, json.dumps(["Network"]), 10 - index),
        )
        db.execute("insert into evidence values('12345TX0010001',?,'exact')", (sha,))
        db.execute(
            "insert into evidence values('12345TX0010002',?,'discovered index product')",
            (sha,),
        )
    db.commit()
    yield db
    db.close()


def test_strict_scope(inventory):
    assert len(b.queue_routes(inventory)) == 5
    inventory.execute("update offering set name='Other'")
    assert not b.queue_routes(inventory)
    inventory.execute("update offering set name='Network'")
    assert all(
        r["plans"] == ["12345TX0010001"]
        and r["network_id"] == "net"
        and r["filter_network"] is False
        for r in b.queue_routes(inventory)
    )
    inventory.execute("update evidence set basis='exact'")
    assert not b.queue_routes(inventory)
    inventory.execute("delete from evidence where plan='12345TX0010002'")
    for networks in ("[]", '["a","b"]', "broken"):
        inventory.execute("update billing_review set networks=?", (networks,))
        assert not b.queue_routes(inventory)


def test_advances_past_completed_failed_and_empty(inventory, tmp_path, monkeypatch):
    def simulate(job):
        index = Path(job[1]["source_path"]).stem
        if index == "0":
            raise FileNotFoundError("Missing asset")
        return {"status": {"1": "empty", "2": "cached"}.get(index, "extracted")}

    monkeypatch.setattr(b, "extract_candidate", simulate)
    path = tmp_path / "test.db"
    result = b.run_queue(path, limit=3, max_workers=100)
    assert [r["status"] for r in result["results"]] == ["failed", "empty", "cached"]
    assert result["results"][0]["reason"] == "missing file"
    assert b.run_queue(path, limit=3, dry_run=True)["selected"] == 2
    assert b.run_queue(path, limit=3)["selected"] == 2
    assert b.run_queue(path)["selected"] == 0
    assert b.run_queue(path, retry_failed=True, dry_run=True)["selected"] == 1
    (tmp_path / "1.json").write_text("changed")
    assert b.run_queue(path, dry_run=True)["selected"] == 1


def test_reader_hash_scope_and_cache_integrity(inventory, tmp_path, monkeypatch):
    folder = tmp_path / b.hashfile(b.READER)
    folder.mkdir()
    route = b.queue_routes(inventory)[0]

    def simulate(cmd, **kwargs):
        assert "--expected-network" in cmd and "--filter-network" not in cmd
        assert kwargs["timeout"] > 0
        part = Path(cmd[cmd.index("--out-dir") + 1])
        part.mkdir()
        (part / "meta.json").write_text(
            json.dumps({"rate_rows": 1, "provider_rows": 1, "rate_provider_rows": 1})
        )
        with duckdb.connect() as conn:
            for name in ("providers", "rates", "rate_providers"):
                conn.execute(
                    "copy (select 1 provider_group_id,'npi' tin_type,'A' tin,'B' npi) to ? (format parquet)",
                    [str(part / (name + ".parquet"))],
                )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(b.subprocess, "run", simulate)
    assert b.extract_candidate((folder, route))["status"] == "extracted"
    assert b.extract_candidate((folder, route))["status"] == "cached"
    with pytest.raises(ValueError, match="route changed"):
        b.extract_candidate((folder, dict(route, network_id="other")))
    (folder / route["digest"] / "rates.parquet").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        b.extract_candidate((folder, route))
    Path(route["source_path"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="Source checksum"):
        b.extract_candidate((folder, route))

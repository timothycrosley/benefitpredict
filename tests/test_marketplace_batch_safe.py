"""Synthetic batch tests, without mounted data or network access."""

import json
import sqlite3
from contextlib import nullcontext
from pathlib import Path

import duckdb
import pytest

from scripts import marketplace_billing as queue
from scripts import marketplace_billing_bundle as batch
from scripts import wa_storage


@pytest.fixture
def sample(tmp_path, monkeypatch):
    reader = tmp_path / "reader"
    reader.write_bytes(b"test reader")
    monkeypatch.setattr(batch, "READER", reader)
    monkeypatch.setattr(queue, "READER", reader)
    monkeypatch.setattr(wa_storage, "ROOT", tmp_path)
    monkeypatch.setattr(batch, "reservation", lambda size: nullcontext(tmp_path))
    monkeypatch.setattr(batch, "REG", tmp_path)
    source = tmp_path / "source.gz"
    source.write_bytes(b"fixture")
    sha = batch.hashfile(source)
    folder = (
        tmp_path
        / "normalized/national-coverage/billing-batch"
        / f"v{queue.QUEUE_VERSION}"
        / batch.hashfile(reader)
    )
    sub = folder / sha
    sub.mkdir(parents=True)
    route = {
        "state": "TX",
        "digest": sha,
        "network_id": "A",
        "network": "Exchange",
        "networks": ["Exchange"],
        "filter_network": False,
        "plans": ["12345TX0010001"],
        "source_path": str(source),
        "source": "https://example.org/hix.gz",
        "action": "review typed roster",
    }
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table offering(state,county,plan,network,name,basis);
        insert into offering values('TX','48001','12345TX0010001','A','Exchange','exact'),
            ('TX','48001','12345TX0010002','B','Off exchange','exact');
        create table evidence(plan,sha,basis);
        create table source(url,sha);
        create table asset(sha,path,bytes);
    """)
    db.execute("insert into source values(?,?)", (route["source"], sha))
    db.execute(
        "insert into asset values(?,?,?)", (sha, str(source), source.stat().st_size)
    )
    db.execute(
        "insert into evidence values('12345TX0010001',?,'exact'),('12345TX0010002',?,'discovered index product')",
        (sha, sha),
    )
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as conn:
        for name, sql in [
            (
                tmp_path / "services",
                "select 'TX' as state,'48001' county,'B' network,'99213' code",
            ),
            (
                tmp_path / "registry",
                """select * from (values ('1000000001','1'),('1000000002','2')) a(npi,kind)
                  cross join (select 'Practice' organization,'75001' postal,'City' city,'TX' as state,'48001' county)""",
            ),
            (
                sub / "providers",
                """select * from (values (1,'1000000001','1000000002'),(2,'1000000001','1000000003'),
                (3,'1000000004','1000000002')) p(provider_group_id,npi,tin)
                cross join (select 'npi' tin_type,'' business_name)""",
            ),
            (
                sub / "rate_providers",
                """select * from (values (1,1),(2,2),(3,3),(4,1),(4,99)) m(rate_group_id,provider_group_id)""",
            ),
            (
                sub / "rates",
                """select * from (values
                (1,'99213',70,'11'),(1,'99214',70,'11'),(1,'99214',100,'11'),
                (1,'99212',70,'11'),(2,'99212',100,'11'),
                (1,'99215',70,'11'),(3,'99215',100,'11'),
                (1,'99202',70,'22'),(4,'99203',70,'11'))
                r(rate_group_id,billing_code,negotiated_rate,service_codes)
                cross join (select 'ffs' negotiation_arrangement,'outpatient' setting,'negotiated' negotiated_type,
                'professional' billing_class,'9999-12-31' expiration_date,'CPT' billing_code_type,'' modifiers)""",
            ),
        ]:
            conn.execute(
                f"copy ({sql}) to ? (format parquet)",
                [str(name.with_suffix(".parquet"))],
            )
    meta = {
        "rate_rows": 9,
        "provider_rows": 3,
        "rate_provider_rows": 5,
        "last_updated_on": "2026-12-01",
        "reporting_entity_name": "Example",
    }
    (sub / "meta.json").write_text(json.dumps(meta))
    audit = {
        "route": route,
        "codes": queue.codes(),
        "meta": meta,
        "queue_version": queue.QUEUE_VERSION,
        "reader_sha": folder.name,
        "hashes": {f.name: batch.hashfile(f) for f in sub.iterdir()},
    }
    (sub / "audit.json").write_text(json.dumps(audit))
    try:
        yield db, sub, route, tmp_path
    finally:
        db.close()


def test_exact_routes_only(sample):
    db, _, route, _ = sample
    assert batch._exact_offerings(db, route) == [("48001", "12345TX0010001", "A")]
    assert not batch._exact_offerings(db, dict(route, network_id="B"))
    db.execute("update evidence set basis='exact'")
    assert not batch._exact_offerings(db, route)


def test_reconciliation_never_credits_or_reuses_stale_leads(sample):
    db, sub, route, root = sample
    db.execute("pragma query_only=on")
    first = batch.reconcile_batch(sub.parent, db, root)
    assert first["verified_gains"] == 0
    assert first["sources"][0]["status"] == "review_required", first
    assert first["sources"][0]["lead_units"] == 1
    path = Path(first["directory"]) / (route["digest"] + ".parquet")
    assert path.parent.parent == root / "staging/national-coverage"
    with duckdb.connect(
        config={"threads": 1, "max_temp_directory_size": "0GB"}
    ) as conn:
        # Only the uncontested office service survives. Conflicts include an
        # unregistered peer with the same biller and a second biller for the same NPI.
        assert conn.execute(
            "select plan,network,code from read_parquet(?)", [str(path)]
        ).fetchall() == [("12345TX0010001", "A", "99213")]
    db.execute("pragma query_only=off")
    db.execute("delete from evidence")
    second = batch.reconcile_batch(sub.parent, db, root)
    assert second["sources"][0]["status"] == "held"
    assert not list(Path(second["directory"]).glob("*.parquet"))
    assert first["directory"] != second["directory"]
    assert not db.execute(
        "select name from sqlite_master where name='billing_batch_unit'"
    ).fetchall()


@pytest.mark.parametrize("damage", ["missing", "changed", "unhashed"])
def test_invalid_manifest_stays_held(sample, damage):
    db, sub, _, root = sample
    if damage == "missing":
        (sub / "meta.json").unlink()
    elif damage == "changed":
        (sub / "meta.json").write_text("{}")
    else:
        path = sub / "audit.json"
        audit = json.loads(path.read_bytes())
        del audit["hashes"]["rates.parquet"]
        path.write_text(json.dumps(audit))
    result = batch.reconcile_batch(sub.parent, db, root)
    assert result["sources"][0]["status"] == "held"
    assert not list(Path(result["directory"]).glob("*.parquet"))


def test_reservation_before_storage_access(monkeypatch, tmp_path):
    def denied(size):
        raise OSError("Insufficient free space")

    monkeypatch.setattr(batch, "reservation", denied)
    with pytest.raises(OSError, match="Insufficient free space"):
        batch.reconcile_batch(tmp_path / "batch", tmp_path / "db")
    assert not list(tmp_path.iterdir())

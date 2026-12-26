"""Synthetic checks for private disclosure evidence, without live sources."""

import hashlib
import json
from compression import zstd
from decimal import Decimal

import pytest

from scripts import marketplace_pos_raw as raw

ITEM = {
    "billing_code_type": "CPT",
    "billing_code": "99213",
    "negotiation_arrangement": "ffs",
}
PRICE = {
    "service_code": ["11"],
    "setting": "outpatient",
    "billing_class": "professional",
    "negotiated_type": "negotiated",
    "expiration_date": "12/31/9999",
    "negotiated_rate": 45,
}


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        45.0,
        "45",
        0,
        -1,
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("sNaN"),
        Decimal("1e600"),
        Decimal("0.001"),
        Decimal("1.00000000000000000000000000001"),
    ],
)
def test_unusable_amount(value):
    assert (
        raw.eligible(PRICE | {"negotiated_rate": value}, ITEM, "11")
        == "unusable_amount"
    )


@pytest.mark.parametrize(
    "places",
    [
        None,
        [],
        "11",
        11,
        {"11": True},
        ["11", "00"],
        ["11", "CSTM-00"],
        ["11", {"code": "22"}],
        ["11", 22],
        ["11", "1"],
        ["11", "１２"],
    ],
)
def test_unknown_place(places):
    assert raw.eligible(PRICE | {"service_code": places}, ITEM, "11") == "unknown_place"


@pytest.mark.parametrize(
    ("updates", "expected"),
    [
        ({}, "active"),
        (
            {
                "expiration_date": "2027-01-01",
                "setting": "both",
                "negotiated_rate": Decimal("9.120"),
            },
            "active",
        ),
        ({"expiration_date": "2026-12-31"}, "historical"),
        ({"expiration_date": "20270101"}, "unknown_date"),
        ({"expiration_date": "00/00/0000"}, "unknown_date"),
        ({"expiration_date": None}, "unknown_date"),
        ({"additional_information": "limit"}, "conditional"),
        ({"alternate_terms": False}, "conditional"),
        ({"billing_code_modifier": ["25"]}, "other_contract"),
        ({"billing_class": "institutional"}, "other_contract"),
        ({"service_code": ["22"]}, "other_setting"),
        ({"setting": "inpatient"}, "other_setting"),
    ],
)
def test_price_scope(updates, expected):
    assert raw.eligible(PRICE | updates, ITEM, "11") == expected


@pytest.mark.parametrize(
    ("peer", "extension", "expected"),
    [
        ({"negotiated_rate": 46}, {}, "multiple"),
        ({"negotiated_rate": 46, "service_code": ["22"]}, {}, "unique"),
        ({"negotiated_rate": 46, "service_code": "11"}, {}, "conditional"),
        ({"negotiated_rate": 46}, {"additional_condition": "unknown"}, "conditional"),
        ({"negotiated_rate": True}, {}, "conditional"),
        ({}, {}, "unique"),
    ],
)
def test_exact_billing_scope(tmp_path, monkeypatch, peer, extension, expected):
    """Duplicate references do not create another price. Other EINs are distinct scopes."""
    monkeypatch.setattr(raw, "ROOT", tmp_path)
    groups = [
        {
            "provider_group_id": gid,
            "network_name": ["Exchange MO"],
            "provider_groups": [{"tin": {"type": "ein", "value": org}, "npi": [11]}],
        }
        for gid, org in [(1, "billA"), (2, "billA"), (3, "billB")]
    ]
    rates = [
        {"provider_references": [1], "negotiated_prices": [PRICE]},
        {"provider_references": [2], "negotiated_prices": [PRICE | peer]} | extension,
        {
            "provider_references": [3],
            "negotiated_prices": [PRICE | {"negotiated_rate": 80}],
        },
    ]
    payload = json.dumps(
        {
            "provider_references": groups,
            "in_network": [ITEM | {"negotiated_rates": rates}],
        }
    ).encode()
    sha = hashlib.sha256(payload).hexdigest()
    archive = tmp_path / "archive/blobs" / sha[:2]
    archive.mkdir(parents=True)
    (archive / (sha + ".json.zst")).write_bytes(zstd.compress(payload))
    row = {
        "code": "99213",
        "npi": 11,
        "org": "tbillA",
        "pos": "11",
        "cents": 4500,
        "recovered": True,
    }
    raw.replay(sha, {"MO-sites": [row]}, tmp_path)
    assert row["raw_scope"] == expected
    assert 8000 not in row["raw_cents"]
    proof = [
        json.loads(line)
        for line in (tmp_path / (sha + ".jsonl")).read_text().splitlines()
    ]
    assert [p["group"] for p in proof] == [1, 2]
    assert proof[1]["rate_extensions"] == sorted(extension)


def test_witness_order(tmp_path, monkeypatch):
    monkeypatch.setattr(raw, "ROOT", tmp_path)
    group = {
        "provider_group_id": 1,
        "network_name": ["Exchange MO"],
        "provider_groups": [{"tin": {"type": "ein", "value": "bill"}, "npi": [11]}],
    }
    places = [str(i) for i in range(11, 31)]
    rate = {
        "provider_references": [1],
        "negotiated_prices": [PRICE | {"service_code": places}],
    }
    data = json.dumps(
        {
            "provider_references": [group],
            "in_network": [ITEM | {"negotiated_rates": [rate]}],
        }
    ).encode()
    sha = hashlib.sha256(data).hexdigest()
    archive = tmp_path / "archive/blobs" / sha[:2]
    archive.mkdir(parents=True)
    (archive / (sha + ".json.zst")).write_bytes(zstd.compress(data))
    rows = [
        {
            "code": "99213",
            "npi": 11,
            "org": "tbill",
            "pos": pos,
            "cents": 4500,
            "recovered": False,
        }
        for pos in reversed(places)
    ]
    raw.replay(sha, {"MO-sites": rows}, tmp_path)
    lines = (tmp_path / (sha + ".jsonl")).read_text().splitlines()
    assert [json.loads(line)["scope"][-1] for line in lines] == places


@pytest.fixture
def private_run(tmp_path, monkeypatch):
    from contextlib import nullcontext

    monkeypatch.setattr(raw, "BASE", tmp_path / "base")
    monkeypatch.setattr(raw, "ROOT", tmp_path)
    monkeypatch.setattr(raw, "reservation", lambda estimate: nullcontext())
    monkeypatch.setattr(raw, "data_directory", lambda path: path)
    return tmp_path


@pytest.mark.parametrize("damage", [None, "panel", "proof", "missing"])
def test_isolation_resume(private_run, damage):
    bad = [
        None,
        b"bad zstd",
        zstd.compress(b'{"truncated":'),
        zstd.compress(b'{"provider_references":[null]}'),
    ]
    jobs = []
    for i, payload in enumerate(bad + [zstd.compress(b"{}")]):
        sha = hashlib.sha256(b"{}").hexdigest() if i == len(bad) else str(i) * 64
        jobs.append((sha, [f"MO{i}"]))
        if payload is not None:
            path = private_run / "archive/blobs" / sha[:2]
            path.mkdir(parents=True, exist_ok=True)
            (path / (sha + ".json.zst")).write_bytes(payload)
    calls = []

    def load(keys):
        calls.extend(keys)
        return {key: [] for key in keys}

    with pytest.raises(ValueError, match="Incomplete census"):
        raw.run_jobs(jobs, load, "alternative-terms-", 10, census=True)
    (prior,) = private_run.glob("alternative-terms-*")
    assert not (prior / "summary.json").exists()
    progress = prior / "progress.json"
    records = json.loads(progress.read_text())
    assert all("error" in records[key] for key, _ in jobs[:-1])
    assert records[sha]["scopes"] == 0
    assert calls[-1] == "MO4"
    if damage == "missing":
        (prior / "MO4.json").unlink()
    if damage == "panel":
        (prior / "MO4.json").write_text("[1]")
    if damage == "proof":
        (prior / (sha + ".jsonl")).write_text("corrupt")
    calls.clear()
    pin = raw.hashfile(progress)
    with pytest.raises(ValueError, match="Checkpoint drift"):
        raw.run_jobs(
            jobs, load, "alternative-terms-", 10, (prior, "wrong"), census=True
        )
    out = raw.run_jobs(
        jobs[-1:], load, "alternative-terms-", 10, (prior, pin), census=True
    )
    assert calls == (["MO4"] if damage else [])
    assert out != prior
    assert raw.hashfile(progress) == pin
    assert (out / "MO4.json").read_text() == "[]"
    assert (out / (sha + ".jsonl")).read_bytes() == b""
    result = json.loads((out / "summary.json").read_text())[sha]
    assert set(result) == {"proof", "panels", "terms", "scopes"}


def test_storage_failure_fatal(private_run):
    def full(keys):
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        raw.run_jobs([("a" * 64, ["MO"])], full, "pos-raw-", 10)

import sqlite3
import zipfile

import pytest

from scripts.marketplace_registry import allowed, load_rules
from scripts.marketplace_triage import sample_failure_pattern
from scripts.marketplace_workers import prepare_additions


def test_unreviewed_batch_cannot_restore_coverage():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table billing_batch_unit(state,plan,county,network,code,new_service);
        insert into billing_batch_unit values('TX','P','48001','N','99213',1);
    """)
    prepare_additions(db)
    assert db.execute("select * from added_service").fetchall() == []


def test_product_rules_only_narrow_scope(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_rules(tmp_path / "absent.json")
    ga, nd, regional, il = load_rules()["product_route_allowlist"]
    net = ga["network"]
    assert allowed(ga, "GA", "70893", "70893GA0030075", net, True, False, set())
    assert not allowed(ga, "GA", "70893", "70893GA0030076", net, True, True, set())
    assert not allowed(ga, "GA", "70893", "70893GA0030075", net, False, True, set())
    assert not allowed(
        nd, "ND", "37160", "37160ND2410030", nd["network"], True, True, set()
    )
    assert not allowed(
        regional,
        "KY",
        "72001",
        "72001KY0020001",
        "72001:KYN001:2027",
        True,
        False,
        set(),
    )
    assert not allowed(
        il, "IL", "27833", "27833IL0010001", "27833:ILN002:2027", True, True, set()
    )


def test_triage_handles_extensionless_archive_and_nonzero_low_amount(tmp_path):
    path = tmp_path / "asset"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("one.json", b'{"in_network":[{"negotiated_rate":0.1}]}')
    assert sample_failure_pattern(path)[0] == "needs_deep_scan"
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("two.json", b"{}")
    assert sample_failure_pattern(path)[0] == "archive_needs_review"


def test_single_bom(tmp_path):
    path = tmp_path / "prefix"
    bom = bytes.fromhex("efbbbf")
    content = b'{"in_network":[]}'
    path.write_bytes(bom + content)
    assert sample_failure_pattern(path)[0] == "needs_deep_scan"
    for prefix in (b"x", bom + bom):
        path.write_bytes(prefix + content)
        assert sample_failure_pattern(path)[0] == "invalid_json_or_corrupt"


def test_nested_string_path_cache_key(tmp_path):
    from argparse import Namespace

    from scripts.marketplace_discovery import replay_key

    path = tmp_path / "evidence.json"
    path.write_text("old")
    for field in ("market", "additional", "enrich", "controls", "handoff"):
        paths = [["me", str(tmp_path)]] if field == "market" else [str(tmp_path)]
        args = Namespace(rules=None, **{field: paths})
        before = replay_key(args)
        path.write_text(field)
        assert replay_key(args) != before


def test_crash_cannot_reuse_parent_proof(tmp_path):
    import json

    from scripts.marketplace_discovery import start_review

    path = tmp_path / "inventory.sqlite"
    (tmp_path / "parent.json").write_text('{"generated_at":1}')
    (tmp_path / "progress.json").write_text(
        json.dumps({"generated_at": 1, "current_basket": [1]})
    )
    db = sqlite3.connect(path)
    db.executescript("""
        create table imported(name primary key,version);
        create table coverage_history(at,inputs);
        insert into coverage_history values(1,'{}');
    """)
    assert start_review(db, tmp_path) == {}
    db.close()
    db = sqlite3.connect(path)
    with pytest.raises(ValueError, match="Checkpoint inputs changed"):
        start_review(db, tmp_path)
    db.close()

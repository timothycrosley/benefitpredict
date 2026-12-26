"""Check one role correction without modifying frozen screening receipts."""

import hashlib
import json

import duckdb
import pytest

from scripts import broad_roster as broad
from scripts.marketplace_bcbstx_overlap import role_pos


def test_90785_role_and_place():
    expected = [("mental", "", ("11",))]
    assert broad.wa.rules("CPT", "90785") == broad.code_rules("90785") == expected
    assert role_pos("90785", "mental", "11,21") == ["11"]
    for role, places in [("mental", ""), ("mental", "21"), ("injection", "11")]:
        assert not role_pos("90785", role, places)
    for code in ("90750", "90756", "90784", "90786", "90789"):
        assert broad.code_rules(code) == [("injection", "", ("11",))]
    assert broad.wa.rules("CPT", "90791") == expected
    assert broad.wa.rules("CPT", "90792") == [("psychiatry", "", ("11",))]


def test_hospital_or_general_clinic_alone_cannot_supply_90785(tmp_path, monkeypatch):
    monkeypatch.setattr(broad, "REG", tmp_path)
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0B"}) as d:
        d.execute(
            """copy (select * from (values
            (1,'2','282N00000X'), (2,'2','261QE0700X'),
            (3,'1','207Q00000X'), (4,'1','103T00000X'),
            (5,'2','282N00000X 261QM0801X')) t(npi,kind,tax)
            cross join (select '22083' county,'CITY' city,'' organization))
            to ? (format parquet)""",
            [str(tmp_path / "registry.parquet")],
        )
        dest = tmp_path / "masked.parquet"
        broad.setup(d, dest)
        ((role, _, _),) = broad.code_rules("90785")
        bit = 1 << list(broad.ROLES).index(role)
        matches = d.execute(
            "select npi from read_parquet(?) where (mask & ?) != 0 order by npi",
            [str(dest), bit],
        ).fetchall()
        assert matches == [(4,), (5,)]


def test_only_one_mapping_changes_and_frozen_rules_are_immutable(tmp_path):
    assert broad.CANDIDATE_WORK != broad.WORK
    rules = broad.mapping()
    assert rules["90785"] == [[list(broad.ROLES).index("mental"), "", ["11"]]]
    broad.write_rules(tmp_path, rules)
    path = tmp_path / "rules.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == broad.CANDIDATE_RULES
    # Revert just this code in memory to reproduce the frozen byte digest.
    previous = dict(rules)
    previous["90785"] = [[list(broad.ROLES).index("injection"), "", ["11"]]]
    original = json.dumps(
        [list(broad.ROLES), sorted(broad.wa.web._BENIGN), previous],
        separators=(",", ":"),
    ).encode()
    assert hashlib.sha256(original).hexdigest() == broad.RULES
    path.write_bytes(original)
    with pytest.raises(ValueError, match="Existing rule receipt differs"):
        broad.write_rules(tmp_path, rules)
    assert path.read_bytes() == original

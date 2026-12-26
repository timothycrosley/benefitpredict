"""Offline check of the 155 pinned UTF-8 BOM triage corrections.

PYTHONPATH=.:src python -B tests/benchmark_marketplace_bom.py [OLD NEW]
Reads only checkpoint metadata. No raw rate data or writes.
"""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from scripts.marketplace_benchmark_check import snapshot
from scripts.wa_storage import ROOT

BASE = ROOT / "staging/national-coverage"
OLD = BASE / "review-l1ugn_g1"
NEW = BASE / "review-lg2ivqqj"
ALL = "096f89b84492393613d4b3109f46a83ab057f1849b1ab90d4cbb0d9ab08e836c"
BOM = "9600d8093d3db1d428a264389f3cb90648196e7932d816548d773d96a5e1e28c"
FIELDS = "sha,finding,pattern,details"
FLAGS = {
    "has_in_network",
    "has_dollar",
    "has_non_dollar",
    "has_professional",
    "has_institutional",
    "has_typed_npi",
    "has_cpt_hcpcs",
    "has_zero_only",
    "broken_provider_fk",
}


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def expected_pattern(details):
    d = json.loads(details)
    if (
        not isinstance(d, dict)
        or d.keys() != FLAGS | {"expiration_years", "other_code_types"}
        or any(type(d[k]) is not bool for k in FLAGS)
    ):
        raise ValueError("Invalid triage flags")
    for key, expected in (("expiration_years", int), ("other_code_types", str)):
        vals = d[key]
        if (
            not isinstance(vals, list)
            or any(type(x) is not expected for x in vals)
            or vals != sorted(set(vals))
        ):
            raise ValueError("Invalid triage values")
    if not d["has_in_network"]:
        return "no_in_network_in_sample"
    if d["broken_provider_fk"]:
        return "broken_provider_fk_in_sample"
    if d["has_zero_only"]:
        return "zero_dollar_rates_only"
    if d["has_non_dollar"] and not d["has_dollar"]:
        return "percentage_or_per_diem_only"
    if d["has_institutional"] and not d["has_professional"]:
        return "institutional_only_in_sample"
    if d["other_code_types"] and not d["has_cpt_hcpcs"]:
        return "non_standard_billing_code_type"
    if d["expiration_years"] and max(d["expiration_years"]) < 2026:
        return "expired_rates_in_sample"
    return "typed_npi_roster_candidate" if d["has_typed_npi"] else "needs_deep_scan"


def compare(db):
    rows = db.execute(f"select {FIELDS} from main.triage_probe order by sha").fetchall()
    target = [r for r in rows if r[2:] == ("invalid_json_or_corrupt", "{}")]
    if (
        len(rows) != 6017
        or digest(rows) != ALL
        or len(target) != 155
        or digest(target) != BOM
    ):
        raise ValueError("Unexpected baseline or BOM cohort")
    saved = db.execute(
        f"select {FIELDS} from candidate.triage_prior_prefix order by sha"
    ).fetchall()
    if (
        saved != target
        or not db.execute(
            "select 1 from candidate.triage_migration where name='bom_v1'"
        ).fetchone()
    ):
        raise ValueError("Missing or changed migration history")
    new = db.execute(
        f"select {FIELDS} from candidate.triage_probe order by sha"
    ).fetchall()
    ids = {r[0] for r in target}
    tally = Counter()
    for before, after in zip(rows, new, strict=True):
        if before[:2] != after[:2]:
            raise ValueError("Source identifiers or original findings changed")
        if before[0] in ids:
            if not after[3] or after[2] != expected_pattern(after[3]):
                raise ValueError(
                    "BOM source classification inconsistent with its details"
                )
            tally[after[2]] += 1
        elif before != after:
            raise ValueError("Non-BOM triage evidence changed")
    return {
        "ok": True,
        "same_identifiers_and_findings": len(rows),
        "unchanged": len(rows) - len(ids),
        "reclassified": sum(tally.values()),
        "prior_prefix_retained": len(saved),
        "cohort_sha256": BOM,
        "candidate_sha256": digest(new),
        "new_patterns": dict(sorted(tally.items())),
    }


def check(old=OLD, new=NEW):
    before, after = snapshot(old), snapshot(new)
    with closing(sqlite3.connect(before[0], uri=True)) as db:
        db.execute("pragma temp_store=memory")
        db.execute("pragma query_only=on")
        db.execute("attach database ? as candidate", (after[0],))
        result = compare(db)
    if before != snapshot(old) or after != snapshot(new):
        raise ValueError("Inventory changed during comparison")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", nargs="?", type=Path, default=OLD)
    parser.add_argument("new", nargs="?", type=Path, default=NEW)
    try:
        outcome = check(**vars(parser.parse_args()))
    except (sqlite3.Error, ValueError, OSError, TypeError) as exc:
        outcome = {"ok": False, "error": str(exc)}
    print(json.dumps(outcome, indent=2))
    raise SystemExit(0 if outcome["ok"] else 1)

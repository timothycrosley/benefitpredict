"""Verify the frozen December candidate and emit the combined scorecard."""

import csv
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

from scripts.additive_assemble import checksum, verify_parent
from scripts.national_verify import require
from scripts.wa_storage import ROOT

REPORTS = ROOT / "reports/national-coordination/integration"
PIN = "4ed5d9439d4d79cd82c0303d4cd667dc90e63de53ef556f833057329478b33f3"
PINS = {
    "additive-parity-ktosmnnd/report.json": "ae4dd11925023656862319f1dbefaa38f8a14dbb7968240597cf2688a9acb868",
    "wa-release-audit-fkz4cry2/report.json": "c092b02e4932372c2537bc0ff82e46f57d3e01c350e10baeae143192ed069288",
    "additive-setting-6tb02sd1/report.json": "0e49d32cb1fb8549558f69726ac53e21f5b5c1adb4f1149ab35e692b5117122c",
    "additive-coverage-d5n4uiu9/report.json": "1450e05842afd2e7497b8d54821f20d12ac49ddcb0117ae1a6e3d719d87a6d5c",
    "../discovery/release-owner-h8ci49ye/summary.json": "08b41445f3dedab62ab7905300728c6be2a89b5dd40669e3d1068b2776b1c2d5",
    "reader-final-zm36r07h/reader.json": "61cb28d95d5254f6ff8fb08f51fd2b4e4d2b81d5670895f99d7cb5b7481cb40f",
    "reader-final-zm36r07h/parity.json": "618dac98fdc0bf9e443426c156eccae9118cf33fcb90554e6a636d035800ecd3",
}


def read(path, pin):
    require(checksum(path) == pin, str(path))
    return json.loads(path.read_bytes())


def check(root):
    c = read(root / "candidate.json", PIN)
    b = verify_parent(root, c["baseline"])
    added = c["added_files"]
    require(
        not (added.keys() & b["files"].keys())
        and b["counts"] == c["preserved_records"],
        "parent shadow",
    )
    expected = set(b["files"]) | set(added) | {"baseline.json", "candidate.json"}
    require(
        {
            str(p.relative_to(root))
            for p in root.rglob("*")
            if p.is_file() or p.is_symlink()
        }
        == expected,
        "unexpected files",
    )
    for name, (size, sha) in added.items():
        f = root / name
        require(
            f.resolve() == f and f.stat().st_size == size and checksum(f) == sha, name
        )
    website = root / "r2/releases" / c["version"] / "index.json"
    idx = read(website, c["version"].removeprefix("additions-"))
    require(idx["inputs"] == c["inputs"] and idx["parent"] == b["bundle"], "parent pin")
    rows = Counter()
    sizes = []
    for state in idx["states"].values():
        for county in state.values():
            sizes.append(sum(x[1] for x in county.values()))
            for kind, item in county.items():
                rows[kind] += item[0]
    parity, wa, setting, coverage, owner, wheel, _ = [
        read(REPORTS / name, pin) for name, pin in PINS.items()
    ]
    require(
        parity["baseline"] == setting["baseline"] == c["baseline"]
        and owner["bundle"] == coverage["bundle"] == b["bundle"]
        and coverage["hf"] == b["revision"]
        and wheel["candidate_sha256"] == PIN,
        "wrong checkpoint",
    )
    require(
        {x["state"]: x["counts"] for x in parity["states"]}
        == {k: v for k, v in b["counts"].items() if k not in {"WA", "medicaid"}}
        and wa["rows"] == b["counts"]["WA"]["prices"],
        "parity",
    )
    require(
        {c["inputs"][k] for k in ("catalog", "prices")}
        <= set(coverage["inputs"].values()),
        "unmatched overlay",
    )
    ledger = REPORTS / "additive-coverage-d5n4uiu9" / coverage["ledger"]["file"]
    require(checksum(ledger) == coverage["ledger"]["sha256"], "changed ledger")
    seen = set()
    before = after = 0
    with gzip.open(ledger, "rt") as f:
        for row in csv.DictReader(f):
            key = tuple(row[k] for k in ("state", "county", "plan_id"))
            old, direct, inferred, new = [
                int(row[k], 16) for k in ("frozen", "direct", "inferred", "union")
            ]
            require(
                key not in seen and new == old | direct | inferred,
                "non-additive " + str(key),
            )
            seen.add(key)
            before += old.bit_count()
            after += new.bit_count()
    e = coverage["expanded"]
    require(
        (len(seen), before, after, e["lost"], coverage["orphan_services"])
        == (e["listings"], e["before"], e["after"], 0, 0),
        "lookup loss",
    )
    counts = sum((Counter(v) for v in b["counts"].values()), Counter())
    require(
        counts["prices"] == setting["total_rows"]
        and rows == {"catalog": 14807, "prices": 6949694, "supplement": 337220},
        "row reconciliation",
    )
    return {
        "candidate_sha256": PIN,
        "baseline": c["baseline"],
        "version": c["version"],
        "receipts": PINS,
        "inputs": c["inputs"],
        "mapping": "Identity by file, row ordinal and original lookup keys. New rows use separate namespaces. No production deduplication or ID substitutions.",
        "preserved": counts,
        "added": rows,
        "additional_existing_inventory_keys": coverage["original"]["new"],
        "removed": 0,
        "changed_parent_rows": 0,
        "unexplained_lookup_losses": 0,
        "scope": coverage["limits"],
        "original": coverage["original"],
        "expanded": e,
        "ledger": coverage["ledger"],
        "owner_review": {
            "unchanged_flags": owner["flags"],
            "estimate_changes": setting["physical"],
            "annual": setting["annual"],
        },
        "delivery": {
            "states": len(idx["states"]),
            "counties": len(sizes),
            "index_bytes": website.stat().st_size,
            "max_county_bytes": max(sizes),
            "median_county_bytes": sorted(sizes)[len(sizes) // 2],
            "added_bytes": sum(x[0] for x in added.values()),
        },
        "authorized": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1]).resolve()), indent=2, sort_keys=True))

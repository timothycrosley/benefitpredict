"""Verify the frozen December candidate and emit the combined scorecard."""

import csv
import gzip
import json
from collections import Counter
from pathlib import Path

from scripts import national_home as home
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
    "reader-public-ckdmxg50/reader.json": "2f2bc654253b9f687bf629b91b49320d62bd9c7fc5b785c7ea5f702b5bf471ce",
    "reader-public-ckdmxg50/parity.json": "5fb26b08d9ac994f8e00d0ed5bc1abae760c8aa63b088ac6a3bed5efa32eb16c",
    "reader-public-ckdmxg50/selection.json": "edfc7405e3108241807a8f2b6cbea9ded1b305243c93b5c7b931da621ecf9250",
    "additive-restored-yof652vd/report.json": "cee2255038a1ace8f7a922e7de436090784660a9628a623861d56b4bd1a223b7",
}


def read(path, pin):
    require(checksum(path) == pin, str(path))
    return json.loads(path.read_bytes())


def check(root, refresh_home=False):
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
    parity, wa, setting, coverage, owner, wheel, differential, selection, restored = [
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
    require(
        differential["candidate_sha256"] == restored["candidate_sha256"] == PIN
        and restored["baseline"] == c["baseline"]
        and selection["selection_ast_equal"]
        and selection["wheel_sha"]
        == wheel["wheel_sha256"]
        == differential["wheel_sha256"]
        and restored["lost"] == 0
        and restored["restored_rows"] == setting["physical"]["lookup_rows"]
        and restored["production_2027_basket"]
        == restored["restored_2027_basket"]
        == {
            "listings": coverage["original"]["listings"],
            "priced": coverage["original"]["before_priced"],
            "keys": coverage["original"]["before"],
        },
        "Calculator coverage changed",
    )
    for path, sha in restored["source_hashes"].items():
        require(checksum(Path(path)) == sha, "Calculator replay stale " + path)
    ledger = REPORTS / "additive-coverage-d5n4uiu9" / coverage["ledger"]["file"]
    require(checksum(ledger) == coverage["ledger"]["sha256"], "changed ledger")
    markets = json.loads((home.ROOT / "site/us/data/states.json").read_bytes())
    states = {k: dict(listings=0, priced=0, services=0) for k in markets}
    plans = {k: set() for k in markets}
    width = len(coverage["ledger"]["codes"])
    require(
        coverage["year"] == 2027
        and width == len(set(coverage["ledger"]["codes"])) == 256
        and all(c["inputs"][k] in coverage["inputs"].values() for k in ("prices", "catalog")),
        "Wrong coverage inputs",
    )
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
            require(min(old, direct, inferred) >= 0 and new.bit_length() <= width, "Invalid service mask")
            state, county, plan = key
            plans[state].add(plan)
            states[state]["listings"] += 1
            states[state]["priced"] += bool(new)
            states[state]["services"] += new.bit_count()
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
    for code, row in states.items():
        row["plans"] = len(plans[code])
    require(sum(v["plans"] for v in states.values()) == e["plans"]
            and sum(v["priced"] for v in states.values()) == e["after_priced"], "Coverage totals")
    summary = dict(parent=b["bundle"], version=c["version"], codes=width,
                   ledger=coverage["ledger"]["sha256"], states=states, observations=rows["prices"])
    if refresh_home:
        home.refresh(summary)
    require(home.snapshot() == summary, "Stale coverage. Run additive_scorecard RC")
    home.update_states(check=True)
    page = (home.ROOT / "site/index.html").read_text()
    require(home.render(page, home.release()) == page, "Stale homepage coverage")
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
        },
        "calculator": {
            "vs_production": restored,
            "wheel_sha256": selection["wheel_sha"],
            "vs_restricted_candidate": "Reinstated the affected records. All original eligibility rules still apply.",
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
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument(
        "--check", action="store_true",
        help="Reject stale public coverage instead of generating it for this release.",
    )
    args = parser.parse_args()
    print(json.dumps(check(args.candidate.resolve(), not args.check), indent=2, sort_keys=True))

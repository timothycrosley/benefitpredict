"""Check two candidate ACNext lists without using the union of conflicting terms."""

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from scripts.discovery_acnext_tiers import FOUR, ROOT, SIX
from scripts.discovery_rates import digest, require
from scripts.discovery_rx_exact import FLAGS

DIRECTORY = Path("build/discovery-acnext-v2")
FILE = DIRECTORY / "tiers-seven.json"
PIN = "d3eabf13c0429fafe1d56e0656a782ceeb5fea153d18fb86e43c94c42989bfc4"


def screen(rows, targets, valid):
    data = defaultdict(list)
    stats = Counter()
    by_plan = defaultdict(Counter)
    for j, r in enumerate(rows):
        code = r.get("rxnorm_id")
        if not isinstance(code, str) or not re.fullmatch("[1-9][0-9]*", code):
            stats["invalid_code"] += 1
            continue
        links = defaultdict(list)
        for a in r["plans"]:
            if 2027 not in a["years"]:
                stats["other_year"] += 1
                continue
            pid = a["plan_id"]
            if pid not in targets:
                stats["outside_family"] += 1
                continue
            require(
                set(a) <= {"plan_id", "plan_id_type", "years", "drug_tier", *FLAGS}
                and a["plan_id_type"] == "HIOS-PLAN-ID"
                and all(type(k) == int for k in a["years"]),
                "Review schema",
            )
            value = (a.get("drug_tier"), *(a.get(k) for k in FLAGS))
            by_plan[pid][str(value[0])] += 1
            links[pid].append(value)
        data[code].append((j, r["drug_name"], links))
    eligible = {}
    held = defaultdict(list)
    for code, items in data.items():
        if len(items) != 1:
            held["repeated_rx"].append(code)
            continue
        [(i, name, links)] = items
        terms = {t for v in links.values() for t in v}
        reason = {
            "partial": set(links) != targets,
            "duplicate": any(len(v) != 1 for v in links.values()),
            "invalid_name": not str(name or "").strip(),
            "missing_tier": any(not t[0] for t in terms),
            "outside_labels": any(t[0] and t[0] not in valid for t in terms),
            "missing_flags": any(type(k) != bool for t in terms for k in t[1:]),
            "tier_collision": len({t[0] for t in terms}) > 1,
            "flag_collision": len({t[1:] for t in terms}) > 1,
        }
        for k, v in reason.items():
            if v:
                held[k].append(code)
        if not any(reason.values()):
            [v] = terms
            eligible[code] = [i, name, *v]
    return {
        "rows": len(rows),
        "ids": sorted(targets),
        "stats": stats,
        "labels": dict(by_plan),
        "held": dict(held),
        "counts": {k: len(v) for k, v in held.items()},
        "eligible": eligible,
    }


def compare(a, b):
    shared = set(a) & set(b)
    return {
        "both": len(shared),
        "only_four": sorted(set(a) - set(b)),
        "only_six": sorted(set(b) - set(a)),
        "name_diff": sorted(k for k in shared if a[k][1] != b[k][1]),
        "tier_diff": sorted(k for k in shared if a[k][2] != b[k][2]),
        "flags_diff": sorted(k for k in shared if a[k][3:] != b[k][3:]),
    }


def review(prefix):
    require(digest(FILE) == PIN, "Assignment drift")
    meta = json.loads(FILE.read_bytes())[prefix]
    result = {}
    for n in [4, 6]:
        src = meta["drug_metadata"][str(n)]
        raw = (ROOT / "raw/parity20" / src["file"]).read_bytes()
        require(
            hashlib.sha256(raw).hexdigest() == src["declared_sha"], "Drug file drift"
        )
        targets = {k for k, row in meta["plans"].items() if row["tiers"] == n}
        d = screen(json.loads(raw), targets, FOUR if n == 4 else SIX)
        d.update(
            source=src,
            flag_order=FLAGS,
            fields=["row_index", "issuer_name_for_drug", "tier", *FLAGS],
        )
        print(
            n,
            len(d["eligible"]),
            d["stats"],
            d["counts"],
            next(iter(d["labels"].values()), None),
        )
        result[str(n)] = d
    diff = compare(result["4"]["eligible"], result["6"]["eligible"])
    print({k: v if type(v) == int else len(v) for k, v in diff.items()})
    return {
        "source_pin": PIN,
        "market": prefix,
        "families": result,
        "comparison": diff,
        "hold": "September metadata only. Check January lists. No claim about coverage, variants, patient cost or delivery.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    out = review("17414NC001")
    path = DIRECTORY / "nc-review.json"
    with path.open("x") as f:
        json.dump(out, f, sort_keys=True, indent=2)
    print(digest(path))

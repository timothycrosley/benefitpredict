"""Anonymous regional holdout of original historical practice disclosure amounts."""

import hashlib
import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median

import duckdb

from scripts.marketplace_practice_browser import (
    OUT,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)

FOLDER = OUT / "group-history-8lfe6ecb"
DIGEST = "f4e99dffa1c33e15f6b98c8b576f8075a8a3e0c7ec0e16507b4566c1f5e28912"


def norm(v):
    return re.sub(r"[^A-Z0-9]", "", v.upper())


def clusters(tokens):
    roots = {}

    def root(k):
        roots.setdefault(k, k)
        while k != roots[k]:
            roots[k] = roots[roots[k]]
            k = roots[k]
        return k

    for org, keys in tokens.items():
        for k in keys:
            roots[root(k)] = root(org)
    return {org: root(org) for org in tokens}


def folds(d, panel, meta):
    for table in ("result", "terms"):
        f = FOLDER / f"{panel}-{table}.parquet"
        require(hashfile(f) == meta["files"][table], "Drift")
        d.read_parquet(str(f)).create_view(table)
    q = d.execute
    identity = defaultdict(set)
    geo = defaultdict(set)
    loc = defaultdict(set)
    for org, county, city, label in q(
        "select distinct org,county,city,provider from result"
    ).fetchall():
        require(org and county and city and label, "Missing site")
        identity[org].add(("name", norm(label)))
        geo[org].update({("county", county), ("city", norm(city))})
    # Include off-panel and modified siblings, independent of amount.
    for org, name, gid, item, rate, code in q(
        "select distinct org,labelname,provider_group_id,item,rate,code from terms"
    ).fetchall():
        require(
            org and gid is not None and item is not None and rate is not None,
            "Missing scope",
        )
        if name:
            identity[org].add(("name", name))
        identity[org].add(("group", gid))
        loc[org].add((code, item, rate))
    require(set(identity) == set(geo) == set(loc), "Scope mismatch")
    roots = clusters(identity)
    footprint = defaultdict(set)
    for org, component in roots.items():
        footprint[component].update(geo[org])

    # One group per organization and comparable service. Stable selection
    # deliberately excludes amount, peer flags, plan and location.
    choices = defaultdict(dict)
    for org, role, code, system, version, gid, prices, all_prices, unresolved in q(
        """select distinct org,role,code,system,version,provider_group_id,
         group_prices,all_prices,unresolved from result where identity_status='exact'
         and (terms->>'setting')='outpatient' and list_contains((terms->'service_code')::varchar[],'11')"""
    ).fetchall():
        require(
            prices and set(prices) <= set(all_prices) and not unresolved,
            "Unresolved term",
        )
        choices[(role, code, system, version), org][gid] = (
            prices,
            len(all_prices) == 1,
        )
    strata = defaultdict(dict)
    for (key, org), options in choices.items():
        gid = min(
            options, key=lambda g: hashlib.sha256(f"holdout1-{g}".encode()).digest()
        )
        strata[key][org] = options[gid]
    for key, targets in strata.items():
        _, code, _, _ = key
        # Use every known org-level locator at sibling prices, plus all
        # connected organization aliases, even when they lack an anchor.
        pins = defaultdict(set)
        for org, component in roots.items():
            pins[component].update(k for k in loc[org] if k[0] == code)
        # Item-only sensitivity treats every rate of the CPT item as linked.
        items = {comp: {("item", i) for _, i, _ in locs} for comp, locs in pins.items()}
        merged = clusters(pins)
        for org, (prices, unambiguous) in targets.items():
            comp = roots[org]
            peers = {
                o
                for o in targets
                if roots[o] != comp and not footprint[roots[o]] & footprint[comp]
            }
            clean = {o for o in peers if pins[comp].isdisjoint(pins[roots[o]])}
            # Collapse other billers with shared locators into a single vote.
            # Remove any component connected transitively to the held-out org.
            clean = {o for o in clean if merged[roots[o]] != merged[comp]}
            strict = {o for o in clean if items[comp].isdisjoint(items[roots[o]])}
            for mode, pool in [
                ("singleton", clean),
                ("group", clean),
                ("item_only", strict),
            ]:
                votes = defaultdict(set)
                for donor in pool:
                    vals, clear = targets[donor]
                    if len(vals) == 1 and (clear or mode != "singleton"):
                        votes[merged[roots[donor]]].add(vals[0])
                donors = [median(x) for x in votes.values()]
                yield (
                    panel,
                    key,
                    org,
                    mode,
                    prices,
                    unambiguous,
                    len(donors),
                    median(donors) if donors else None,
                )


def score(rows, n):
    single = [r for r in rows if len(r[4]) == 1]
    predicted = [r for r in single if r[6] >= n]
    errors = [abs(r[-1] - r[4][0]) / r[4][0] for r in predicted]
    groups = defaultdict(list)
    for r, e in zip(predicted, errors, strict=True):
        groups[r[2]].append(e <= 0.10)
    return {
        "groups": len(rows),
        "single_truth": len(single),
        "predicted": len(predicted),
        "orgs": len(groups),
        "exact": errors.count(0),
        "within10": sum(e <= 0.1 for e in errors),
        "within20": sum(e <= 0.2 for e in errors),
        "mape": sum(errors) / len(errors) if errors else None,
        "median_ape": median(errors) if errors else None,
        "macro_org_within10": sum(sum(v) / len(v) for v in groups.values())
        / len(groups)
        if groups
        else None,
        "multi_no_point_truth": len(rows) - len(single),
    }


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(2000000):
        source = checked(FOLDER / "report.json", DIGEST)
        require(
            len(source["panels"])
            == len({v["source"] for v in source["panels"].values()})
            == 16,
            "Shared disclosure or missing panel",
        )
        rows = []
        for panel, meta in source["panels"].items():
            with duckdb.connect(
                config={
                    "threads": 1,
                    "max_temp_directory_size": "0GB",
                    "memory_limit": "190MB",
                }
            ) as d:
                rows.extend(folds(d, panel, meta))
        stats = {}
        for mode in sorted({r[3] for r in rows}):
            subset = [r for r in rows if r[3] == mode]
            stats[mode] = {n: score(subset, n) for n in (1, 3, 5)}
            stats[mode]["markets"] = {
                panel: score([r for r in subset if r[0] == panel], 3)
                for panel in source["panels"]
            }
            stats[mode]["stable_targets"] = score([r for r in subset if r[5]], 3)
        detail = {
            "pin": DIGEST,
            "credit": 0,
            "results": stats,
            "limitations": "One fixed group per biller and service within each product panel. Matching system, version, role and unmodified outpatient office inclusion. Item/rate connected donors contribute one vote per cluster. Item-only requires unrelated items. Hold out all known named billing aliases and shared groups, county and city. No NPI graph in these inputs. Selected prior matches only, no site or patient estimates.",
        }
        out = Path(
            tempfile.mkdtemp(prefix="practice-holdout-", dir=data_directory(OUT))
        )
        dest = out / "report.json"
        dest.write_text(json.dumps(detail, indent=2))
        print(
            out,
            hashfile(dest),
            {k: {n: v[n] for n in (1, 3)} for k, v in stats.items()},
        )


if __name__ == "__main__":
    main()

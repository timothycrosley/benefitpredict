"""Identify public keys at risk if a research inventory replaces a live route."""

import argparse
import gzip
import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from scripts.discovery_release import (
    CHECKPOINT,
    LIVE,
    STAGE,
    checked,
    digest,
    encode,
    require,
)
from scripts.wa_storage import ROOT, data_directory, reservation


def baseline(index):
    graph = json.loads(checked(index, LIVE))
    for state, entry in sorted(graph["states"].items()):
        folder = ROOT / "staging/broad-20261223/public" / state
        meta = json.loads(checked(folder / "index.json", entry["sha256"]))
        count, pin = meta["tables"]["plans"]
        rows = json.loads(gzip.decompress(checked(folder / "plans.json.gz", pin)))
        require(len(rows) == count and meta["state"] == state, "Plan release mismatch")
        yield state, rows


def guards(db):
    rules = defaultdict(list)
    for t in (
        "variant_only_hold",
        "variant_market_hold",
        "la_market_hold",
        "market_conflict",
    ):
        fields = "network,index_sha,reason," + (
            "null" if t == "market_conflict" else "plan"
        )
        for n, h, reason, p in db.execute(f"select {fields} from {t}"):
            rules[p, n].append([t, h, reason])
    excludes = {
        (p, c): ["county_exclusion", reason, h]
        for p, c, reason, h in db.execute(
            "select plan,county,reason,proof from county_exclusion"
        )
    }
    for p, c, h in db.execute(
        "select plan,county,sha from cdphp_review where status='outside contract'"
    ):
        require((p, c) not in excludes, "Duplicate exclusion")
        excludes[p, c] = ["cdphp_review", "outside contract", h]
    return rules, excludes


def assess(index, db, out):
    rules, excludes = guards(db)
    counts = defaultdict(Counter)
    hit = set()
    totals = Counter()
    remaining = Counter()
    for st, rows in baseline(index):
        current = {
            (p, c): (canonical, n)
            for p, c, canonical, n in db.execute(
                "select plan,county,canonical_plan,network from current_basket where state=?",
                (st,),
            )
        }
        flags = {
            (p, c): n
            for p, c, n in db.execute(
                "select plan_id,county,network from rate_overlap_hold where state=?",
                (st,),
            )
        }
        seen = set()
        for row in rows:
            year = row["year"]
            totals[year] += 1
            if year != 2027:
                continue
            p, c, n = row["plan_id"], row["county"], row["network"]
            k = p, c
            require(k not in seen, "Duplicate production key")
            seen.add(k)
            tags = []
            if k in excludes:
                hit.add(k)
                tags.append(excludes[k][0])
            if k not in current:
                tags.append("missing_in_review")
                canonical, net = None, None
            else:
                canonical, net = current[k]
                if canonical != p:
                    tags.append("renamed")
                if n != net:
                    tags.append("network_differs")
            if k in flags:
                tags.append(
                    "review_overlap" if flags[k] == n else "other_network_overlap"
                )
            details = rules.get((p, n), []) + rules.get((None, n), [])
            tags.extend(sorted({d[0] for d in details}))
            if not tags:
                continue
            for tag in tags:
                counts[tag]["lookups"] += 1
                counts[tag]["network_pointer"] += int(bool(n))
                counts[tag][st] += 1
            result = {
                "state": st,
                "year": year,
                "plan": p,
                "county": c,
                "production": row,
                "research_id": canonical,
                "research_network": net,
                "flags": tags,
                "exclusion": excludes.get(k),
                "rules": details,
            }
            out.write(encode(result) + b"\n")
        remaining[st] = len(current.keys() - seen)
    require(hit == set(excludes), "Missing production exclusion key")
    return {"production": totals, "review_only_keys": remaining, "flags": counts}


def run(index):
    os.umask(0o077)
    dbfile = STAGE / "inventory.sqlite"
    wal = Path(str(dbfile) + "-wal")
    require(not wal.exists() or not wal.stat().st_size, "Pending WAL")
    with (
        reservation(60000000) as root,
        closing(
            sqlite3.connect(dbfile.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db,
    ):
        folder = Path(
            tempfile.mkdtemp(
                prefix="release-owner-",
                dir=data_directory(root / "reports/national-coordination/discovery"),
            )
        )
        dest = folder / "review.jsonl.gz"
        with gzip.GzipFile(str(dest), mode="xb", mtime=0) as out:
            report = assess(index, db, out)
        report.update(
            review=CHECKPOINT,
            bundle=LIVE,
            sha256=digest(dest.read_bytes()),
            scope="2027 published plan rows vs private inventory. Overlapping flags, no removal instructions. A network pointer does not prove a price. Keep 2026 and WA unchanged.",
        )
        (folder / "summary.json").write_bytes(encode(report) + b"\n")
        print(folder, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("bundle_index", type=Path)
    run(p.parse_args().bundle_index)

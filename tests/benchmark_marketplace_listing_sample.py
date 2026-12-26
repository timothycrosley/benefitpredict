"""Blinded all-code listing sample. Review ALL witnesses before ruling a listing invalid."""

import csv
import hashlib
import json
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import duckdb

from scripts.marketplace_admission_originals import LOSS, OUT, PINS
from scripts.marketplace_any_scope import SCORE_SHA
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests.benchmark_marketplace_county_loss import REVIEW, prior_sets, snapshot

SEED = "bp-2026-12-25-listing-validation-v1"


def rank(key):
    return hashlib.sha256(
        json.dumps([SEED, *key], separators=(",", ":")).encode()
    ).hexdigest()


def draw(groups, limit=4):
    require(limit > 0, "Invalid allocation")
    for stratum, ids in sorted(groups.items()):
        n = min(limit, len(ids))
        for key in sorted(ids, key=rank)[:n]:
            yield (rank(key), key, stratum, len(ids), n)


def service_mix():
    score = ROOT / "reports/basket-5nklk3w3"
    meta = score / "report.json"
    require(hashfile(meta) == SCORE_SHA, "Score drift")
    pins = json.loads(meta.read_bytes())["files"]
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "250MB", "max_temp_directory_size": "0B"}
    ) as d:
        for table in ("services", "basket"):
            f = score / (table + ".parquet")
            require(hashfile(f) == pins[f.name], "Changed service metadata")
            d.read_parquet(str(f)).create_view(table)
        return {
            (s, c, n): m
            for s, c, n, m in d.execute(
                """select state,county,network,list(distinct category order by category) from services join basket using(code) group by all"""
            ).fetchall()
        }


def build():
    require(hashfile(LOSS) == PINS[0], "Ledger drift")
    with LOSS.open() as f:
        reasons = {
            (r["state"], r["plan"], r["county"]): r["reason"] for r in csv.DictReader(f)
        }
    added = {k for k, v in reasons.items() if v == "new_reviewed"}
    lost = reasons.keys() - added
    snap = snapshot(REVIEW)
    with closing(sqlite3.connect(snap[0], uri=True)) as db:
        db.execute("pragma query_only=on")
        db.execute("pragma temp_store=memory")
        raw, ip = prior_sets(db)
        scope = {
            (s, p, c): (issuer, network)
            for s, p, c, issuer, network in db.execute(
                "select state,plan,county,issuer,network from offering"
            )
        }
    require(
        snap == snapshot(REVIEW)
        and lost <= raw <= scope.keys()
        and not raw & added
        and (len(raw), len(lost), len(added)) == (69825, 13220, 13),
        "Review drift",
    )
    mixes = service_mix()
    groups = defaultdict(list)
    for key in sorted(raw):
        s, _p, c = key
        issuer, network = scope[key]
        mix = mixes.get((s, c, network), [])
        category = (
            "inpatient route" if key in ip else ("|".join(mix) or "no basket metadata")
        )
        groups[
            s,
            str(issuer or "unknown"),
            network or "unknown",
            reasons.get(key, "retained"),
            category,
        ].append(key)
    return groups


def run():
    with reservation(45_000_000):
        groups = build()
        sample = sorted(draw(groups))
        out = Path(tempfile.mkdtemp(prefix="listing-sample-", dir=data_directory(OUT)))
        counts = Counter()
        with (
            (out / "review.csv").open("x", newline="") as a,
            (out / "weights.csv").open("x", newline="") as b,
        ):
            review, weights = csv.writer(a), csv.writer(b)
            review.writerow(["id", "state", "plan", "county", "issuer", "network"])
            weights.writerow(
                [
                    "id",
                    "state",
                    "issuer",
                    "network",
                    "decision",
                    "categories",
                    "population",
                    "sampled",
                ]
            )
            for uid, key, stratum, pop, n in sample:
                review.writerow([uid, *key, *stratum[1:3]])
                weights.writerow([uid, *stratum, pop, n])
                counts[stratum[3]] += 1
        summary = {
            "seed": SEED,
            "population": 69825,
            "sample": len(sample),
            "strata": len(groups),
            "sample_by_decision": counts,
            "adjudicated": 0,
            "files": {f.name: hashfile(f) for f in out.glob("*.csv")},
        }
        (out / "summary.json").write_text(json.dumps(summary, indent=2))
        print(out, summary)


if __name__ == "__main__":
    run()

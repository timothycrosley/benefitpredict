"""Freeze independent exclusion sets. Usage: run from worktree with PYTHONPATH=.:src."""

import csv
import json
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

from benchmark_marketplace_county_loss import REVIEW, reconcile, snapshot

from scripts.marketplace_observations import EVIDENCE, PIN
from scripts.marketplace_pos_overlay import RAW, RAW_PIN, checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

FOLDER = EVIDENCE.parent
PANEL = FOLDER / "panel-loss-4mxkm8ny/waterfall.json"
PRED = FOLDER / "prediction-q4taou61/evaluation.json"
UPSTREAM = FOLDER / "upstream-office-o8kh3i_h/review.json"


def build():
    proof = checked(EVIDENCE / "report.json", PIN)
    raw = checked(RAW / "summary.json", RAW_PIN)
    panel = checked(
        PANEL, "f80d43864babe5f26fa2e8e611bc209377b312ec6b2b946b696d94c5ee27f866"
    )
    pred = checked(
        PRED, "3bade1a94ec0d68d562a102334f512cace9e34ff7e6a9f8ae01c37a64d5361e8"
    )

    keys = []
    before = snapshot(REVIEW)
    with closing(sqlite3.connect(before[0], uri=True)) as db:
        db.execute("pragma temp_store=memory")
        db.execute("pragma query_only=on")
        counties = reconcile(db, keys)
    require(snapshot(REVIEW) == before and len(keys) == 13233, "County drift")
    out = Path(tempfile.mkdtemp(dir=data_directory(FOLDER), prefix="filter-review-"))
    with (out / "county-changes.csv").open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(["state", "plan", "county", "reason"])
        w.writerows(keys)
    counts = Counter()
    losses = Counter()
    for v in proof["waterfall"].values():
        for k in ("before", "old", "corrected", "combined"):
            for i, col in enumerate(("links", "services", "listings")):
                counts[k + "_" + col] += v[k][i]
        for r in v["waterfall"]:
            losses[
                "+".join(
                    k
                    for k in ("missing", "multiple", "shared_label", "different_prices")
                    if r[k]
                )
                or "clear"
            ] += r["count_star()"]
    require(sum(losses.values()) == counts["before_links"], "Denominator mismatch")
    strata = Counter()
    weights = Counter()
    with (out / "sample-strata.csv").open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "panel",
                "issuer",
                "state",
                "network",
                "role",
                "code",
                "pos",
                "hold",
                "shared_label",
                "different_prices",
                "raw",
                "n",
                "population_weight",
            ]
        )
        for receipt in raw.values():
            for p, v in receipt["panels"].items():
                for x in checked(RAW / (p + ".json"), v["sha"]):
                    if x["recovered"]:
                        continue
                    row = (
                        p,
                        x["plan_id"][:5],
                        p[:2],
                        proof["panels"][p]["network"],
                        x["role"],
                        x["code"],
                        x["pos"],
                        x["reason"],
                        x["shared_label"],
                        x["different_prices"],
                        x["raw_scope"],
                    )
                    strata[row] += 1
                    weights[row] += x["stratum_size"] / min(2, x["stratum_size"])
        for row, n in sorted(strata.items()):
            w.writerow([*row, n, weights[row]])
    require(sum(weights.values()) == 1123574 + 5309, "Sample weights")
    report = {
        "private": True,
        "county_audit": counties,
        "panels": [{"stage": x["stage"], **x["totals"]} for x in panel["stages"]],
        "professional_27_panel_census": counts,
        "overlaps_on_original_links": losses,
        "targeted_link_recovery_share_of_excluded": proof["links"]
        / (counts["before_links"] - counts["old_links"]),
        "miss_share_among_original_retained_plus_recovered": proof["links"]
        / counts["combined_links"],
        "consumer_price_false_negative_rate": None,
        "independently_confirmed_invalid": None,
        "sampling": {
            "n": sum(strata.values()),
            "scope": "Up to two deterministic witnesses per panel, service code, role, place, exclusion and collision class. This sample is conditional on remaining held places. Raw amount agreement only, not validity of an encounter. Weights project back to witness counts, not clients or contract counts.",
            "population": sum(weights.values()),
            "raw": proof["raw_counts"],
        },
        "professional_fee": pred["professional_fee"],
        "institutional": pred["institutional"],
        "pins": {
            str(p): hashfile(p)
            for p in [
                PANEL,
                PRED,
                UPSTREAM,
                EVIDENCE / "report.json",
                RAW / "summary.json",
                out / "sample-strata.csv",
                out / "county-changes.csv",
            ]
        },
    }
    (out / "waterfall.json").write_text(json.dumps(report, indent=2))
    print(out, counts, losses, len(strata))


if __name__ == "__main__":
    with reservation(16000000):
        build()

"""Measure historical source support on a frozen sample. Never adjudicate current eligibility."""

import csv
import json
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from tests import benchmark_marketplace_alternative_holdout as h
from tests.benchmark_marketplace_listing_sample import REVIEW, rank, snapshot

FRAME = h.OUT / "listing-sample-wa10ohuc"


def evidence():
    sources = h.checked(h.BASE / "summary.json", h.PIN)
    index = h.checked(h.INDEX / "report.json", h.INDEX_PIN)
    receipts = h.checked(h.CONTROL / "summary.json", h.CONTROL_PIN)
    frame = FRAME / "review.csv"
    h.require(
        h.hashfile(frame)
        == "ecc807a3db19f423cf25057b9c89d012ffbc04425057a8a8f9f52bf20f6a9669",
        "Review drift",
    )
    found = defaultdict(set)
    for k, m in sorted(sources.items()):
        with h.duckdb.connect(config={**h.CONFIG, "memory_limit": "380MB"}) as d:
            h.panel(d, k, m, receipts[m["source"]], index[k])
            d.execute(
                "create temp table cases as select id,plan plan_id,county from read_csv(?,all_varchar=true) where network=? and state=?",
                [str(frame), m["network"], k[:2]],
            )
            rows = d.execute("""select distinct id,role,code,pos,'single' from cases join o using(plan_id,county)
   semi join verified using(org,npi,code,pos,cents) where displayable
   union select distinct id,role,code,pos,case when status='multiple observed amounts' then 'multiple' else 'identity' end
   from cases join a using(plan_id,county) where role_place and snapshot is not null and review!='expanded or new plan'
   and status in ('multiple observed amounts','billing identity only')""").fetchall()
            for uid, r, c, p, kind in rows:
                if any(
                    r == role and not mod and p in pos
                    for role, mod, pos in h.wa.rules(
                        "CPT" if c.isdigit() else "HCPCS", c
                    )
                ):
                    found[uid].add((k, c, r, p, kind))
    return found


FRAME_PIN = "26e0f48f8a0002829b3249e44f95edbad1e291149b45a3e09aa6935ba38ab0bc"
PREVIOUS_EVIDENCE = "dad94c0cd98c8445d3d0380d66a5e231604f84d21e4f0638e994a5a50ffa424f"


def route_class(db, row):
    """Report regional additions separately without reassigning the frozen strata."""
    s, n, i = row["state"], row["network"], row["issuer"]
    supplemental = (s in {"PA", "NJ", "NV"} and n == f"{i}:{s}N001:2027") or (s, n) in {
        ("ND", "37160:NDN001:2027"),
        ("AL", "69461:AL:EXGN"),
    }
    if supplemental:
        (data,) = db.execute(
            "select prior,basis,network from offering where state=? and plan=? and county=?",
            (s, row["plan"], row["county"]),
        )
        if data == ("missing route", "inferred product match", n):
            return (
                "supplemental inpatient route"
                if s == "AL"
                else "supplemental regional route"
            )
    return (
        "legacy inpatient route" if row["categories"] == "inpatient route" else "other"
    )


def classify(found, out):
    frame = h.checked(FRAME / "summary.json", FRAME_PIN)
    for filename, digest in frame["files"].items():
        h.require(h.hashfile(FRAME / filename) == digest, "Changed frame")
    index = h.checked(h.INDEX / "report.json", h.INDEX_PIN)
    routes = {(k[:2], v["network"]): k for k, v in index.items()}
    h.require(len(routes) == len(index) == 27, "Ambiguous panel network")
    snap = snapshot(REVIEW)
    seen = set()
    strata = Counter()
    counts = defaultdict(Counter)
    sample = Counter()
    population = Counter()
    path = out / "listing-status.csv"
    with (
        (FRAME / "review.csv").open(newline="") as review,
        (FRAME / "weights.csv").open(newline="") as weights,
        path.open("x", newline="") as dest,
        closing(sqlite3.connect(snap[0], uri=True)) as db,
    ):
        db.execute("pragma query_only=on")
        db.execute("pragma temp_store=memory")
        rr = csv.DictReader(review)
        ww = csv.DictReader(weights)
        headings = list(
            dict.fromkeys(
                [
                    *rr.fieldnames,
                    *ww.fieldnames,
                    "weight",
                    "route_class",
                    "panel",
                    "status",
                    "support",
                    "adjudication",
                ]
            )
        )
        writer = csv.DictWriter(dest, fieldnames=headings)
        writer.writeheader()
        for row, weight in zip(rr, ww, strict=True):
            uid = row["id"]
            h.require(
                all(row[k] == weight[k] for k in row.keys() & weight.keys())
                and uid == rank((row["state"], row["plan"], row["county"]))
                and uid not in seen,
                "Frame mismatch",
            )
            seen.add(uid)
            row.update(weight)
            key = (
                row["state"],
                row["issuer"],
                row["network"],
                row["decision"],
                row["categories"],
                int(row["population"]),
                int(row["sampled"]),
            )
            strata[key] += 1
            w = Fraction(key[-2], key[-1])
            route = route_class(db, row)
            panel = routes.get((row["state"], row["network"]))
            values = found.get(uid, ())
            h.require(
                all(v[0] == panel for v in values), "Evidence linked to wrong panel"
            )
            status = (
                "historical support"
                if values
                else (
                    "in panel without eligible witness"
                    if panel
                    else "outside reviewed panels"
                )
            )
            support = "+".join(sorted({v[-1] for v in values}))
            if values:
                counts[row["decision"]][support] += 1
            category = (
                row["categories"]
                if row["categories"] in {"no basket metadata", "inpatient route"}
                else "basket metadata"
            )
            for group in (
                "all",
                "decision/" + row["decision"],
                "route/" + route,
                "metadata/" + category,
                "state/" + row["state"],
            ):
                sample[group, status] += 1
                population[group, status] += w
            writer.writerow(
                row
                | {
                    "weight": str(w),
                    "route_class": route,
                    "panel": panel,
                    "status": status,
                    "support": support,
                    "adjudication": "unreviewed",
                }
            )
    h.require(
        snapshot(REVIEW) == snap
        and found.keys() <= seen
        and len(seen) == frame["sample"],
        "Frame coverage drift",
    )
    h.require(
        len(strata) == frame["strata"]
        and all(n == k[-1] == min(k[-2], 4) for k, n in strata.items()),
        "Allocation drift",
    )
    h.require(
        sum(k[-2] for k in strata) == frame["population"] == 69825, "Population drift"
    )
    totals = defaultdict(dict)
    for (group, status), n in sorted(sample.items()):
        value = population[group, status]
        totals[group][status] = {
            "sample": n,
            "weighted_listings": float(value),
            "exact_weight": str(value),
        }
    return {
        "counts": counts,
        "by_status": totals,
        "population": frame["population"],
        "sample": len(seen),
        "unreviewable": len(seen) - len(found),
        "frame_sha256": FRAME_PIN,
        "status_sha256": h.hashfile(path),
        "panel_index": h.INDEX_PIN,
        "scope": "Every sampled listing remains unadjudicated. Weight = stratum population / sampled. Historical term support is not current availability. Absence of a witness is not an invalid listing. Supplemental route flags leave frozen categories and weights unchanged. The prior frame excludes the 13 new reviewed additions.",
    }


def run():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with h.reservation(60_000_000):
        found = evidence()
        out = Path(
            tempfile.mkdtemp(prefix="listing-evidence-", dir=h.data_directory(h.OUT))
        )
        with (out / "evidence.csv").open("x", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                ["id", "panel", "code", "role", "pos", "historical_amount_support"]
            )
            for uid, records in sorted(found.items()):
                w.writerows((uid, *v) for v in sorted(records))
        h.require(
            h.hashfile(out / "evidence.csv") == PREVIOUS_EVIDENCE,
            "Historical support drift",
        )
        report = {
            **classify(found, out),
            "matched": len(found),
            "frame": str(FRAME),
            "current_adjudications": 0,
            "historical_only": True,
            "sha": h.hashfile(out / "evidence.csv"),
        }
        (out / "summary.json").write_text(json.dumps(report, indent=2))
        print(
            out,
            h.hashfile(out / "summary.json"),
            report["by_status"]["all"],
            report["by_status"].get("route/supplemental inpatient route"),
            report["unreviewable"],
        )


if __name__ == "__main__":
    run()

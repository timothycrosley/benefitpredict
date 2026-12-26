"""Append an immutable private checkpoint reference after dashboard verification."""

import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from scripts.marketplace_coordination import SHARED
from scripts.marketplace_discovery import DEST, REVIEW
from scripts.marketplace_resume import checkpoint
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def changes(parent, current):
    before, after = parent["basket"], current["basket"]
    return {
        key: after[key] - before[key]
        for key in (
            "listings",
            "plans",
            "priced",
            "direct_services",
            "direct_negotiated",
            "product_services",
            "target",
            "national_proxy_points",
        )
    }


def describe(directory, dashboard, report, sources):
    score = directory / "integration/scorecard.json"
    manifest = dashboard / "manifest.json"
    summary = json.loads(score.read_bytes())
    web = json.loads(manifest.read_bytes())
    page = dashboard / "index.html"
    gaps = dashboard / "service-gaps.csv"
    require(
        web["private"] is True
        and web["checkpoint"] == report["generated_at"]
        and web["inputs"] == sources
        and web["web"] == hashfile(page)
        and web["service_index"]["gaps"] == hashfile(gaps),
        "Unmatched local dashboard",
    )
    for key in ("expanded", "current_basket", "rate_review", "aws_usd"):
        require(summary[key] == report[key], "Stale integrated " + key)
    return {
        "private": True,
        "checkpoint": report["generated_at"],
        "parent": json.loads((directory / "parent.json").read_bytes()),
        "scope": summary["scope"],
        "listing_credit": summary["metrics"]["2027_listing"],
        "tier_design_credit": summary["metrics"].get("tier_design"),
        "zip_reference_counts": web["service_index"].get("zip_reference_counts", {}),
        "missing_basket_listings": summary["current_basket"][0]["listings"]
        - summary["current_basket"][0]["priced"],
        "directory_review": {
            key: report.get("directory_review", {}).get(key)
            for key in (
                "reviewed_digest_plans",
                "remaining_digest_plans",
                "fully_screened_digests",
            )
        },
        "processing": {
            key: report.get(key)
            for key in ("completed_attempts", "elapsed", "tasks_per_second")
        },
        "basket": summary["current_basket"][0],
        "any_including_historical_and_inferred": report["any_price_including_inferred"],
        "aws_usd": report["aws_usd"],
        "files": {
            str(p): hashfile(p)
            for p in [
                score,
                directory / "backlog.csv",
                directory / "progress.json",
                manifest,
                page,
                gaps,
            ]
        },
    }


def append(folder, name, payload):
    with tempfile.NamedTemporaryFile(dir=folder) as f:
        f.write(json.dumps(payload, indent=2).encode())
        f.flush()
        os.fsync(f.fileno())
        path = folder / (name + ".json")
        os.link(f.name, path)
        return path


def handoff(dashboard):
    require(
        REVIEW
        and dashboard.resolve().parent == DEST.parent
        and dashboard.name.startswith("comparison-"),
        "Isolated comparison required",
    )
    with (
        reservation(1_000_000),
        closing(
            sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db,
    ):
        report, sources = checkpoint(db, DEST)
        require(
            report == json.loads((DEST / "progress.json").read_bytes()),
            "Pending checkpoint",
        )
        payload = describe(DEST, dashboard, report, sources)
        folder = data_directory(SHARED / "integration/checkpoints")
        parent = folder / (Path(payload["parent"]["source"]).name + ".json")
        if parent.is_file():
            prior = json.loads(parent.read_bytes())
            require(
                prior["checkpoint"] == payload["parent"]["generated_at"],
                "Parent receipt drift",
            )
            payload["change_from_parent"] = changes(prior, payload)
        return append(folder, REVIEW, payload)


if __name__ == "__main__":
    print(handoff(Path(sys.argv[1])))

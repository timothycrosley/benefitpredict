"""Reconstruct an explicit private-only replay from a completed discovery checkpoint."""

import argparse
import json
import shlex
import sqlite3
import sys
from pathlib import Path

from scripts.marketplace_discovery import DEST, REVIEW
from scripts.national_verify import require


def arguments(inputs, inventory, build, ranges):
    result = [
        inputs["score"],
        str(inventory),
        str(build),
        "--resume",
        "--billing-ranges",
        str(ranges),
    ]
    for key in (
        "virginia",
        "kentucky",
        "minnesota",
        "participation",
        "illinois_designs",
        "il_areas",
        "il_routes",
        "cdphp",
        "nv_identity",
        "nj_identity",
        "nj_hospitals",
        "blue_designs",
        "blue_routes",
        "ct_benchmark",
        "ct_individual",
        "ma_individual",
        "aspirus",
        "ky_documents",
        "perry",
        "medical_gzip",
        "ga_discovery",
        "me_exchange",
        "facilities",
        "ne_admissions",
        "al_admissions",
        "nd_office",
    ):
        if key in inputs:
            result.extend(["--" + key.replace("_", "-"), inputs[key]])
    for key, opt in [("admissions", "links"), ("term_review", "settings")]:
        if key in inputs:
            result.extend(["--" + opt, inputs[key]])
    for key in sorted(inputs):
        if key.startswith("market_"):
            result.extend(["--market", key[7:], inputs[key]])
    if "preliminary_areas" in inputs:
        result.extend(
            ["--handoff", inputs["preliminary_areas"], inputs["preliminary_rates"]]
        )
    for key, opt in [
        ("area_controls", "controls"),
        ("enrichment", "enrich"),
        ("additional_markets", "additional"),
        ("premium_libraries", "premium-libraries"),
        ("limited_libraries", "limited-libraries"),
        ("supplements", "supplements"),
    ]:
        if key in inputs:
            paths = json.loads(inputs[key])
            require(
                isinstance(paths, list)
                and all(isinstance(p, str) and Path(p).is_absolute() for p in paths),
                "Invalid package list",
            )
            if paths:
                result.extend(["--" + opt, *paths])
    return result


def checkpoint(db, directory):
    """Select the report committed in history, including a pending file after a crash."""
    row = db.execute(
        "select at,inputs from coverage_history order by at desc limit 1"
    ).fetchone()
    require(row is not None, "No completed discovery checkpoint")
    stamp, payload = row
    inputs = json.loads(payload)
    require(
        inputs == dict(db.execute("select name,version from imported")),
        "Checkpoint inputs changed",
    )
    for filename in ("progress.json", "progress.pending.json"):
        path = directory / filename
        if path.is_file():
            report = json.loads(path.read_bytes())
            if (
                report.get("generated_at") == stamp
                and not report.get("running")
                and report.get("current_basket")
            ):
                return report, inputs
    raise ValueError("No complete report matches the inventory checkpoint")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inventory", "build", "ranges"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--reviewed-participation", type=Path)
    parser.add_argument("--incremental", action="store_true")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--triage-limit", type=int, default=0)
    parser.add_argument("--public-pages", action="store_true")
    parser.add_argument("--discover-leads", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        report, inputs = checkpoint(db, DEST)
        if args.run or args.reviewed_participation:
            require(
                REVIEW and (DEST / "parent.json").is_file(),
                "Fork a private review first",
            )
            parent = json.loads((DEST / "parent.json").read_bytes())
            require(
                parent["generated_at"] == report["generated_at"], "Use a fresh fork"
            )
        if args.reviewed_participation:
            from scripts.marketplace_rate_overlap import APPROVED
            from scripts.national_release import hashfile

            path = args.reviewed_participation.resolve()
            require(
                path.parent == DEST.parent
                and hashfile(path / "manifest.json") in APPROVED,
                "Unknown participation review",
            )
            inputs["participation"] = str(path)
    finally:
        db.close()
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "scripts.marketplace_discovery",
        *arguments(
            inputs,
            args.inventory.resolve(),
            args.build.resolve(),
            args.ranges.resolve(),
        ),
    ]
    if args.incremental:
        cmd.append("--incremental")
    if args.workers:
        cmd.extend(["--workers", str(args.workers)])
    if args.triage_limit > 0:
        cmd.extend(["--triage-limit", str(args.triage_limit)])
    if args.public_pages:
        cmd.append("--public-pages")
    if args.discover_leads:
        cmd.append("--discover-leads")
    print((f"BP_REVIEW={REVIEW} " if REVIEW else "") + shlex.join(cmd), flush=True)
    if args.run:
        import subprocess

        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()

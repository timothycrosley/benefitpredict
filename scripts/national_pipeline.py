"""Prepare private state candidates or build the expanded lookup from a verified baseline.

Use --follow for the original estimator normalization batch. Use --lookup-reader
on the retained December inputs for the full search release. Neither mode publishes.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.national_batch import OUT, queue, read
from scripts.national_prices import BASE, process
from scripts.national_release import build


def groups():
    weights = Counter()
    for row in read("parity20/filings-2027"):
        weights[row["state"]] += int(row["projected_member_months"])
    inventory = json.loads(Path("build/pricecheck19/meta.json").read_bytes())
    eligible = {h for _, h, _, _ in queue()}
    states = defaultdict(dict)
    for state, _, carrier, _, _, _, hashes, *_ in inventory.values():
        uhc = bool(re.search(r"united\s*health|\buhc\b", carrier, re.IGNORECASE))
        for h in eligible.intersection(hashes):
            states[state][h] = states[state].get(h, False) or uhc
    for row in read("expansion/route-files"):
        if row["sha256"] in eligible:
            states[row["hios_id"][5:7]].setdefault(row["sha256"], False)
    for state, _ in weights.most_common():
        if state != "WA":
            yield state, states[state]


def run(follow):
    states = dict(groups())
    finished = {}
    excluded = set()
    while True:
        available = {p.parent.name for p in OUT.glob("*/meta.json")}
        failures = set()
        with (OUT / "progress.jsonl").open() as log:
            for line in log:
                if line.endswith("\n"):
                    rec = json.loads(line)
                    if len(rec) > 3:
                        failures.add(rec[1])
        pending = False
        for state, jobs in states.items():
            missing = jobs.keys() - available - failures
            pending |= bool(missing)
            current = jobs.keys() & available
            if finished.get(state) == current:
                continue
            work = [
                (h, jobs[h])
                for h in sorted(current)
                if not (BASE / state / (h + ".parquet")).exists()
                and (state, h) not in excluded
            ]
            for i in range(0, len(work), 32):
                batch = work[i : i + 32]
                try:
                    process(state, batch)
                except duckdb.Error:
                    for job in batch:
                        try:
                            process(state, [job])
                        except duckdb.Error as exc:
                            excluded.add((state, job[0]))
                            print("REVIEW", state, job[0], str(exc)[:250], flush=True)
            if not missing:
                print("ASSEMBLE", state, len(current), len(jobs), flush=True)
                try:
                    build(state)
                except (ValueError, duckdb.Error) as exc:
                    print("HOLD", state, str(exc)[:250], flush=True)
                finished[state] = current
        if not follow or not pending:
            break
        time.sleep(90)


def lookup(reader):
    """Run each bounded phase separately so its memory is returned to the OS."""
    if not reader.is_file():
        raise FileNotFoundError(reader)
    for module, *options in [
        ("national_breadth",),
        ("broad_roster",),
        ("broad_roster", "--reader", str(reader.resolve())),
        ("broad_release",),
        ("broad_web",),
        ("broad_verify",),
        ("broad_coverage",),
    ]:
        subprocess.run(
            [sys.executable, "-B", "-m", "scripts." + module, *options], check=True
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--follow", action="store_true")
    mode.add_argument(
        "--lookup-reader", type=Path, help="Path to benefitpredict-breadth"
    )
    args = parser.parse_args()
    if args.lookup_reader:
        lookup(args.lookup_reader)
    else:
        run(args.follow)

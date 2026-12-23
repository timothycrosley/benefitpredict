"""Read-only report. Track completed files separately from exact plan link candidates."""

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from scripts.national_batch import OUT, queue, read


def report():
    jobs = {h: n for _, h, _, n in queue()}
    completed = {}
    for f in OUT.glob("*/meta.json"):
        if f.parent.name not in jobs:
            continue
        meta = json.loads(f.read_bytes())
        if meta["rate_rows"] and all(
            (f.parent / (k + ".parquet")).is_file()
            for k in ["providers", "rates", "rate_providers"]
        ):
            completed[f.parent.name] = meta
    errors = set()
    if (OUT / "progress.jsonl").exists():
        for line in (OUT / "progress.jsonl").open():
            if line.endswith("\n"):
                record = json.loads(line)
                if len(record) > 3:
                    errors.add(record[1])
    errors.difference_update(completed)
    priority = Counter()
    for r in read("parity20/filings-2027"):
        priority[r["state"]] += int(r["projected_member_months"])
    sources = defaultdict(set)
    candidates = defaultdict(dict)
    meta = json.loads(Path("build/pricecheck19/meta.json").read_bytes())
    for st, h, _, _ in queue():
        sources[st].add(h)
    for v in meta.values():
        sources[v[0]].update(set(v[6]) & jobs.keys())
    for row in read("expansion/route-files"):
        if row["sha256"] in jobs:
            sources[row["hios_id"][5:7]].add(row["sha256"])
    for row in read("parity20/reconciled"):
        hios = row["hios_id"]
        v = meta.get(hios)
        if (
            v
            and v[0] == row["state"]
            and v[1] == row["year"]
            and v[3] == "exact"
            and row["identity"] == "catalog HIOS"
            and row["assignment"] == "exact"
        ):
            candidates[v[0]][hios] = set(v[6]) & jobs.keys()
    for state, weight in priority.most_common():
        paths = sources[state]
        yield [
            state,
            weight,
            len(paths),
            len(paths & completed.keys()),
            len(paths & errors),
            sum(jobs[h] for h in paths),
            sum(jobs[h] for h in paths & completed.keys()),
            sum(bool(files & completed.keys()) for files in candidates[state].values()),
        ]
    print(
        f"{len(completed)}/{len(jobs)} distinct files, {len(errors)} failures, "
        f"{sum(jobs[h] for h in completed):,}/{sum(jobs.values()):,} bytes, "
        f"{sum(m['rate_rows'] for m in completed.values()):,} normalized rows",
        file=sys.stderr,
    )


if __name__ == "__main__":
    writer = csv.writer(sys.stdout)
    writer.writerow(
        [
            "state",
            "projected_member_months",
            "files",
            "normalized",
            "failures",
            "bytes",
            "normalized_bytes",
            "exact_candidates",
        ]
    )
    writer.writerows(report())

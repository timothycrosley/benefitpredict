"""Read-only prefix benchmark. Run with PYTHONPATH=.:src and python -B.

Pass a quiescent pre-sampled review directory or inventory.sqlite. Includes
pool startup, reads and classification. Excludes SQL and comparison. Measures
retained-file triage only. No cache eviction, network traffic or output files.
"""

import argparse
import hashlib
import json
import re
import sqlite3
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from scripts.wa_storage import reservation

COUNT = 1200
PREFIX = 262144
ORDERS = ((1, 6), (6, 1)) * 2


def _hash(rows):
    return hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _snapshot(path):
    snapshot = []
    for suffix in ("", "-wal", "-journal"):
        file = path.with_name(path.name + suffix)
        if file.is_symlink():
            raise ValueError("Unexpected database link")
        if suffix and not file.exists():
            continue
        info = file.stat()
        if suffix and info.st_size:
            raise ValueError(
                f"Require a fully checkpointed inventory without active {suffix}"
            )
        snapshot.append((info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return snapshot


def _inputs(db, root):
    rows = db.execute(
        """
        select t.sha,a.path,t.pattern,t.details from triage_probe t join asset a using(sha)
        order by t.sha collate binary limit ?
    """,
        (COUNT,),
    ).fetchall()
    if len(rows) != COUNT or len({r[0] for r in rows}) != COUNT:
        raise ValueError(f"Require {COUNT} distinct pre-sampled digests")
    paths = []
    expected = []
    for sha, raw, pattern, details in rows:
        if not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("Invalid digest")
        p = Path(raw).resolve(strict=True)
        if (
            root not in p.parents
            or not p.is_file()
            or p.stat().st_dev != root.stat().st_dev
        ):
            raise ValueError(f"Unexpected location for {sha}")
        paths.append(p)
        expected.append((sha, pattern, json.loads(details)))
    return paths, expected


def _measure(paths, expected, sample):
    def probe(path):
        pattern, details, _ = sample(path, max_bytes=PREFIX)
        return pattern, details

    elapsed = {1: [], 6: []}
    for order in ORDERS:
        for workers in order:
            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                observed = list(pool.map(probe, paths))
            elapsed[workers].append(time.perf_counter() - start)
            for (sha, pattern, details), result in zip(expected, observed, strict=True):
                if result != (pattern, details):
                    raise ValueError(
                        f"Classification or details drift for {sha} with {workers} workers"
                    )
    n = len(paths)
    seconds = {k: statistics.median(v) for k, v in elapsed.items()}
    return {
        "scope": "retained prefix sampling only",
        "sources": n,
        "prefix_bytes": PREFIX,
        "source_list_sha256": _hash([r[0] for r in expected]),
        "classification_and_details_sha256": _hash(expected),
        "patterns": dict(Counter(r[1] for r in expected)),
        "worker_order": ORDERS,
        "matched_saved_results": sum(len(o) for o in ORDERS) * n,
        "workers": {
            str(k): {
                "round_seconds": elapsed[k],
                "median_seconds": sec,
                "seconds_per_source": sec / n,
                "sources_per_second": n / sec,
            }
            for k, sec in seconds.items()
        },
        "speedup_6_vs_1": seconds[1] / seconds[6],
    }


def benchmark(path):
    with reservation(0) as root:
        from scripts.marketplace_triage import sample_failure_pattern

        if path.is_dir():
            path = path / "inventory.sqlite"
        path = path.absolute()
        if (
            path.name != "inventory.sqlite"
            or path.parent.parent != root / "staging/national-coverage"
            or path.resolve(strict=True) != path
            or not path.is_file()
            or path.stat().st_dev != root.stat().st_dev
        ):
            raise ValueError("Require private national coverage inventory")
        before = _snapshot(path)
        with closing(
            sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as db:
            db.execute("pragma query_only=on")
            db.execute("pragma temp_store=memory")
            paths, expected = _inputs(db, root)
        summary = _measure(paths, expected, sample_failure_pattern)
        if _snapshot(path) != before:
            raise ValueError("Inventory changed during benchmark")
        return {"review": path.parent.name, **summary}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    print(
        json.dumps(benchmark(parser.parse_args().inventory), sort_keys=True, indent=2)
    )

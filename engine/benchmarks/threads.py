"""Separate PyO3 call costs and GIL-free scaling, with deterministic output."""

import concurrent.futures
import json
import statistics
import time
from pathlib import Path

import benefitpredict_native as native

root = Path("build/engine-bench")
work = json.loads(Path("engine/benchmarks/workloads.json").read_text())
request = (root / "profile.json").read_text()
claim = json.dumps(
    {"schema_version": 1, "operation": "cost_share", "input": work["single"]}
)
assert json.loads(native.execute_json(claim))["result"]["owe_cents"] == 7400
reference = native.execute_json(request)
assert len(json.loads(reference)["result"]) == work["chunk"]
reps = work["repetitions"]


def measure(task):
    runs = []
    for _ in range(reps):
        start = time.perf_counter_ns()
        task()
        runs.append((time.perf_counter_ns() - start) / 1e6)
    return {"median_ms": statistics.median(runs), "samples_ms": runs}


def repeat(payload, count, expect):
    for _ in range(count):
        if native.execute_json(payload) != expect:
            raise ValueError("Unstable native output")


results = {
    "claim_100000": measure(lambda: repeat(claim, 100000, native.execute_json(claim)))
}
for n in (1, 2, 4, 8):
    # Identical chunks isolate concurrency effects from market variation.
    with concurrent.futures.ThreadPoolExecutor(n) as pool:

        def run(n=n):
            futures = [
                pool.submit(repeat, request, 1000 // n, reference) for _ in range(n)
            ]
            for future in futures:
                future.result()

        results[f"workers_{n}"] = measure(run)
print(json.dumps(results, indent=2))

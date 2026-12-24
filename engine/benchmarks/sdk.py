"""Full public Python API, including local plan reads and object creation."""
import json
import statistics
from pathlib import Path
from time import perf_counter

import benefitpredict as bp

work = json.loads(Path("engine/benchmarks/workloads.json").read_text())
start = perf_counter()
wa = bp.load("WA")
print("cache_open_ms", (perf_counter() - start) * 1000)
lo, hi = work["age_cycle"]
people = [
    bp.Household("King", [lo + i % (hi - lo + 1), 36, i % 18])
    for i in range(1000)
]
care = bp.Care(events=[bp.Claim("pcp", allowed=150)])
expected = None
for workers in (1, 2, 4):
    runs = []
    for _ in range(work["repetitions"]):
        start = perf_counter()
        results = [
            [(q.id, q.annual_cost, q.status) for q in c.plans]
            for c in wa.simulate(
                people, care, year=2027, batch_size=16, workers=workers
            )
        ]
        runs.append(perf_counter() - start)
        assert len(results) == len(people)
        assert all(len(rows) == 51 for rows in results)
        if expected is None:
            expected = results
        assert results == expected
    print(workers, statistics.median(runs), runs, flush=True)

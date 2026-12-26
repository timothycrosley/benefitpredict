"""Original-source census of Centene terms withheld for amount or label ambiguity.

Record once per source and scope, without multiplying by listings. No coverage
admission or change in the base participation screen.
"""

from collections import defaultdict

import duckdb

from scripts.marketplace_pos_overlay import checked
from scripts.marketplace_pos_raw import BASE, PIN, resume_args, run_jobs
from scripts.national_release import hashfile
from scripts.national_verify import require

OUT = BASE.parent
CONFIG = {"threads": 1, "memory_limit": "550MB", "max_temp_directory_size": "0GB"}


def targets(d, path, *, controls=False):
    """One representative cents value for the reader. Verify the full set downstream."""
    cur = d.execute(
        """
      select code,npi,org,pos,min(cents) cents,false recovered
      from read_parquet(?) where displayable=?
      group by code,npi,org,pos order by all""",
        [str(path),controls],
    )
    names = [c[0] for c in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def census(resume=None, *, controls=False):
    meta = checked(BASE / "summary.json", PIN)
    jobs = defaultdict(list)
    for k, r in meta.items():
        jobs[r["source"]].append(k)

    def load(panels):
        with duckdb.connect(config=CONFIG) as d:
            scopes = {}
            for k in panels:
                p = BASE / (k + "-observations.parquet")
                require(hashfile(p) == meta[k]["files"][p.name], "Source drift")
                scopes[k] = targets(d, p, controls=controls)
            return scopes

    return run_jobs(
        sorted(jobs.items()),
        load,
        "singleton-controls-" if controls else "alternative-terms-",
        2_000_000_000,
        resume,
        census=True,
    )


if __name__ == "__main__":
    census(resume_args())

"""Expand the December release from verified normalized inputs, without new ingestion."""

import json
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.national_batch import OUT
from scripts.national_catalog import encode
from scripts.national_pipeline import groups
from scripts.national_public_check import BUNDLE
from scripts.national_release import CANDIDATES, hashfile, link_tables
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

WORK = ROOT / "compact/broad-20261223"
STAGE = ROOT / "staging/broad-20261223/release"
MANIFEST = WORK / "routes.json"


def baseline():
    path = Path("build/national-handoff.json")
    require(hashfile(path) == BUNDLE, "unexpected baseline")
    return json.loads(path.read_bytes())


def previous(state):
    return CANDIDATES / baseline()["states"][state]["sha256"][:16] / state


def routes():
    """Tie each source to counties actually offered on its approved networks."""
    jobs = dict(groups())
    by_source = defaultdict(dict)
    require(set(jobs) == set(baseline()["states"]), "unexpected markets")
    for state, sources in jobs.items():
        with duckdb.connect(
            config={"threads": 2, "max_temp_directory_size": "0GB"}
        ) as db:
            link_tables(db, state)
            require(
                db.execute(
                    """select count(*) from ((from plans except all from read_parquet(?))
             union all (from read_parquet(?) except all from plans))""",
                    [str(previous(state) / "plans.parquet")] * 2,
                ).fetchone()[0]
                == 0,
                state + " route drift",
            )
            for (
                h,
                counties,
            ) in db.execute("""select digest, list(distinct county order by county)
              from files join (select distinct network,county from plans) using(network)
              group by digest order by digest""").fetchall():
                require(h in sources and len(h) == 64, "unexpected digest")
                by_source[h][state] = [sources[h], counties]
        print(state, len(by_source), flush=True)
    rows = []
    for h, targets in by_source.items():
        meta = json.loads((OUT / h / "meta.json").read_bytes())
        require(
            meta["rate_rows"] > 0
            and meta["checks"]
            and not any(c["missing_rosters"] for c in meta["checks"]),
            h,
        )
        rows.append([h, meta["rate_rows"], targets])
    return rows


def main():
    with reservation(2_000_000_000, packaging=True):
        data_directory(WORK)
        rows = routes()
        data = encode(rows)
        if MANIFEST.exists():
            require(MANIFEST.read_bytes() == data, "input drift")
        else:
            temp = MANIFEST.with_suffix(".tmp")
            temp.write_bytes(data)
            temp.rename(MANIFEST)
        print(len(rows), sum(r[1] for r in rows), hashfile(MANIFEST))


if __name__ == "__main__":
    main()

"""Offline exhaustive verification of the release graph and all price block entries."""

import argparse
import gzip
import json
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

from scripts.additive_assemble import verify_parent
from scripts.additive_baseline import BUNDLE
from scripts.broad_verify import verify_blocks
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def replay(job):
    root, state, meta, count, out = job
    folder = (root / "r2" / meta["prices"]).parent
    source = root / "library" / state
    index = json.loads((folder / "index.json").read_bytes())
    begin = time.monotonic()
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "2GB",
            "max_temp_directory_size": "0GB",
        }
    ) as db:
        for name in ("providers", "plans"):
            values = json.loads(
                gzip.decompress((folder / (name + ".json.gz")).read_bytes())
            )
            rows = db.execute(
                "select to_json(t) from read_parquet(?) t",
                [str(source / (name + ".parquet"))],
            ).fetchall()
            require(
                len(values) == len(rows) == index["tables"][name][0] == count[name]
                and all(
                    json.loads(a[0]) == b for a, b in zip(rows, values, strict=True)
                ),
                state + " " + name,
            )
        require(
            sum(v[0] for v in index["parts"].values()) == count["prices"],
            state + " price count",
        )
        verify_blocks(db, index, folder, source / "prices.parquet")
    report = {
        "state": state,
        "index": meta["sha256"],
        "counts": count,
        "elapsed": time.monotonic() - begin,
    }
    (out / (state + ".json")).write_text(json.dumps(report))
    print(state, count["prices"], report["elapsed"], flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("pin")
    args = parser.parse_args()
    with reservation(2_000_000) as disk:
        out = Path(
            tempfile.mkdtemp(
                prefix="additive-parity-",
                dir=data_directory(disk / "reports/national-coordination/integration"),
            )
        )
        print(out, flush=True)
        root = data_directory(args.root)
        baseline = verify_parent(root, args.pin)
        states = json.loads((root / "r2" / BUNDLE).read_bytes())["states"]
        jobs = [(root, st, m, baseline["counts"][st], out) for st, m in states.items()]
        jobs.sort(key=lambda j: -j[3]["prices"])
    # No spill and no dataset writes. Each worker leaves one tiny receipt.
    with ProcessPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(replay, jobs))
    with reservation(1_000_000):
        verify_parent(root, args.pin)
        (out / "report.json").write_text(
            json.dumps({"baseline": args.pin, "states": results}, indent=2)
        )


if __name__ == "__main__":
    main()

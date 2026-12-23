"""Verify the website representation against every Parquet row before activation."""

import argparse
import gzip
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

from scripts.broad_publish import sha, state_files
from scripts.broad_web import WEB
from scripts.national_breadth import STAGE, baseline, previous
from scripts.national_catalog import encode
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import reservation

COLUMNS = "network,county,provider_id,basis,role,modifier,cents,snapshot,scope,sources"
AUDIT = Path("build/broad23/audit")


def verify_blocks(db, index, folder, path):
    require(index["columns"] == COLUMNS.split(","), "positional column order")
    cursor = db.execute(
        f"select code,json_array({COLUMNS}) from read_parquet(?)", [str(path)]
    )
    block = -1
    raw = b""
    offset = 0
    for code in sorted(index["codes"]):
        n, i = index["parts"][code]
        if i != block:
            require(
                i == block + 1 and (block < 0 or raw[offset:] == b"}"),
                "unexpected trailing codes",
            )
            block = i
            raw = gzip.decompress((folder / f"part-{block}.json.gz").read_bytes())
            offset = 0
        header = (b"{" if offset == 0 else b",") + encode(code) + b":["
        require(raw.startswith(header, offset), "missing code " + code)
        offset += len(header)
        left = n
        while left:
            rows = cursor.fetchmany(min(left, 8192))
            require(
                len(rows) == min(left, 8192) and all(k == code for k, _ in rows),
                "wrong code or count " + code,
            )
            body = (b"," if left < n else b"") + b",".join(
                value.encode() for _, value in rows
            )
            require(raw.startswith(body, offset), "changed billing unit " + code)
            offset += len(body)
            left -= len(rows)
        require(raw.startswith(b"]", offset), "unexpected billing units " + code)
        offset += 1
    require(
        raw[offset:] == b"}" and cursor.fetchone() is None,
        "extra website or Parquet data",
    )


def verify(state):
    folder = WEB / state
    source = STAGE / state
    entry, _, _ = state_files(state)
    index = json.loads((folder / "index.json").read_bytes())
    old = json.loads((previous(state) / "web/index.json").read_bytes())
    require(set(old["codes"]) <= set(index["codes"]), state + " lost codes")
    require(
        hashfile(previous(state) / "plans.parquet")
        == hashfile(source / "plans.parquet"),
        "plan file drift",
    )
    with duckdb.connect(
        config={
            "threads": 1,
            "enable_progress_bar": False,
            "memory_limit": "3GB",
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
                len(rows) == len(values) == index["tables"][name][0]
                and all(json.loads(r[0]) == v for r, v in zip(rows, values)),
                state + " " + name,
            )
        verify_blocks(db, index, folder, source / "prices.parquet")
    receipt = encode([entry, hashfile(folder / "snapshot.json")])
    (AUDIT / state).write_bytes(receipt)
    print("Compared", state, len(index["codes"]), flush=True)


def candidate():
    root = baseline()
    require(len(root["states"]) == 50 and "WA" not in root["states"], "scope")
    for state in root["states"]:
        entry, _, _ = state_files(state)
        require(
            (AUDIT / state).read_bytes()
            == encode([entry, hashfile(WEB / state / "snapshot.json")]),
            "stale audit " + state,
        )
        root["states"][state] = entry
    return encode(root)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--follow", action="store_true")
    cli.add_argument("states", nargs="*")
    args = cli.parse_args()
    pending = args.states or list(baseline()["states"])
    require(set(pending) <= set(baseline()["states"]), "scope")
    AUDIT.mkdir(parents=True, exist_ok=True)
    with reservation(2_000_000_000), ProcessPoolExecutor(6) as pool:
        while pending:
            ready = [s for s in pending if (WEB / s / "entry.json").is_file()]
            ready.sort(key=lambda s: -(STAGE / s / "prices.parquet").stat().st_size)
            list(pool.map(verify, ready))
            pending = [s for s in pending if s not in ready]
            if pending:
                require(args.follow, "missing " + str(pending))
                time.sleep(10)
        if not args.states:
            body = candidate()
            (AUDIT.parent / "candidate.json").write_bytes(body)
            print("Verified bundle", sha(body))


if __name__ == "__main__":
    main()

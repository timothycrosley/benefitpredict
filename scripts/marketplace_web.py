"""Prepare a private local preview. Never move the website pin or upload files."""

import argparse
import gzip
import json
import shutil
import tempfile
from pathlib import Path

import duckdb

from scripts.broad_release import scanner
from scripts.broad_verify import verify_blocks
from scripts.broad_web import WEB, export, store
from scripts.marketplace_product import REVIEWS
from scripts.national_breadth import STAGE
from scripts.national_catalog import DEST, encode
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def reuse(state, source, folder, db, scan):
    old = WEB / state
    index = json.loads((old / "index.json").read_bytes())
    for table in ("prices", "providers"):
        require(
            hashfile(source / (table + ".parquet"))
            == hashfile(STAGE / state / (table + ".parquet")),
            "Cannot reuse changed table",
        )
    for key, digest in [("providers", index["tables"]["providers"][1])] + [
        ("part-" + str(i), sha) for i, sha in enumerate(index["blocks"])
    ]:
        path = folder / (key + ".json.gz")
        shutil.copyfile(old / path.name, path)
        require(hashfile(path) == digest, "Changed block")
    rows = table_rows(db, source, "plans")
    scan.walk(rows)
    index["tables"]["plans"] = [
        len(rows),
        store(folder / "plans.json.gz", encode(rows)),
    ]
    (folder / "index.json").write_bytes(encode(index))


def table_rows(db, source, table):
    return [
        json.loads(r)
        for (r,) in db.execute(
            "select to_json(t) from read_parquet(?) t",
            [str(source / (table + ".parquet"))],
        ).fetchall()
    ]


def build(source, folder):
    state = source.name
    changed = state in REVIEWS or "billing" in json.loads(
        (source / "snapshot.json").read_bytes()
    )
    scan = scanner()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "6GB", "max_temp_directory_size": "0GB"}
    ) as db:
        if changed:
            export(state, folder, scan, db, candidate=source)
        else:
            reuse(state, source, folder, db, scan)
        index = json.loads((folder / "index.json").read_bytes())
        for table in ("plans", "providers"):
            n, digest = index["tables"][table]
            path = folder / (table + ".json.gz")
            require(hashfile(path) == digest, "Table hash")
            rows = json.loads(gzip.decompress(path.read_bytes()))
            require(
                len(rows) == n and rows == table_rows(db, source, table), "Table drift"
            )
        if changed:
            verify_blocks(db, index, folder, source / "prices.parquet")
        cat = DEST / state / "catalog.json.gz"
        require(
            hashfile(cat)
            == json.loads((DEST / "index.json").read_bytes())["states"][state][
                "sha256"
            ][cat.name],
            "Catalog hash",
        )
        shutil.copyfile(cat, folder / cat.name)
        return {
            "catalog": hashfile(folder / cat.name),
            "index": hashfile(folder / "index.json"),
            "snapshot": hashfile(source / "snapshot.json"),
        }


def run(candidate):
    with reservation(30_000_000_000) as root:
        out = data_directory(
            root / "staging/national-coverage" / ("preview-" + candidate.name)
        )
        print(out, flush=True)
        states = json.loads((candidate / "manifest.json").read_bytes())
        for state, receipt in states.items():
            source = candidate / state
            require(
                receipt["state"] == state
                and receipt["private"]
                and source.parent == candidate,
                "State",
            )
            for name, sha in receipt["sha256"].items():
                require(hashfile(source / name) == sha, "Changed source")
            dest = out / state
            if dest.exists():
                prior = json.loads((dest / "checked.json").read_bytes())
                require(
                    prior["snapshot"] == hashfile(source / "snapshot.json"),
                    "Candidate drift",
                )
                require(
                    hashfile(dest / "index.json") == prior["index"]
                    and hashfile(dest / "catalog.json.gz") == prior["catalog"],
                    "Preview index drift",
                )
                index = json.loads((dest / "index.json").read_bytes())
                for name, (_, digest) in index["tables"].items():
                    require(
                        hashfile(dest / (name + ".json.gz")) == digest,
                        "Preview table drift",
                    )
                for i, digest in enumerate(index["blocks"]):
                    require(
                        hashfile(dest / f"part-{i}.json.gz") == digest,
                        "Preview block drift",
                    )
                continue
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                folder = Path(tmp) / state
                folder.mkdir()
                verified = build(source, folder)
                (folder / "checked.json").write_bytes(encode(verified))
                folder.rename(dest)
                print(state, "checked", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    run(parser.parse_args().candidate)

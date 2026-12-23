"""Recheck the December Marketplace and Medicaid files before public distribution.

Read existing candidates, verify their contents and print the checked counts.
"""

import gzip
import json
from pathlib import Path

import duckdb

from scripts.national_coverage import CACHE
from scripts.national_release import CANDIDATES, DEST, VERSION, hashfile
from scripts.national_verify import check, require
from scripts.wa_scan import BILLING, Scan
from scripts.wa_storage import ROOT

BUNDLE = "57692a76aba0196fe578583707a4719515528a2be8fcf14a8cea2ec212160624"
MEDICAID = "medicaid-directory-2026.12.20.1"
CONFIG = {"threads": 2, "memory_limit": "4GB", "max_temp_directory_size": "0GB"}


def catalog_check(db, state, hashes, scan):
    folder = DEST / state
    for name in ("catalog.json.gz", "catalog.parquet", "counties.json"):
        require(hashfile(folder / name) == hashes[name], state + " " + name)
    payload = json.loads((folder / "counties.json").read_bytes())
    require(payload["state"] == state, state)
    for book in payload["catalogs"].values():
        book["plans"] = []
    for key, pos, year, pid, raw in db.execute(
        "select * from read_parquet(?) order by catalog, ordinal",
        [str(folder / "catalog.parquet")],
    ).fetchall():
        book = payload["catalogs"][key]
        plan = json.loads(raw)
        require(
            len(book["plans"]) == pos and book["year"] == year and pid == plan["id"],
            state + " catalog join",
        )
        book["plans"].append(plan)
    require(
        payload
        == json.loads(gzip.decompress((folder / "catalog.json.gz").read_bytes())),
        state + " web catalog",
    )
    scan.walk(payload)


def directory_check(db, scan, expected):
    folder = ROOT / "staging" / MEDICAID
    doc = json.loads((folder / "directory.json").read_bytes())
    rows = []
    for pos, state, raw in db.execute(
        "select position, state, directory from read_parquet(?) order by position",
        [str(folder / "directory.parquet")],
    ).fetchall():
        row = json.loads(raw)
        require(pos == len(rows) and state == row["state"], "directory index")
        rows.append(row)
    require(
        doc["states"] == rows
        and len(rows) == len(expected)
        and {row["state"] for row in rows} == expected,
        "directory join",
    )
    for row in rows:
        require(
            set(row) == {"state", "plans", "documents", "unresolved_references"},
            "unexpected Medicaid fields",
        )
        require(
            all(set(p) == {"name", "materials"} for p in row["plans"]),
            "unexpected Medicaid plans",
        )
        require(
            all(
                set(d) <= {"url", "checked", "reviewed"}
                for d in row["documents"].values()
            ),
            "unexpected document fields",
        )
    scan.walk(doc)
    return {
        "states": len(rows),
        "plans": sum(len(x["plans"]) for x in rows),
        "documents": sum(len(x["documents"]) for x in rows),
        "unresolved": sum(x["unresolved_references"] for x in rows),
    }


def audit():
    bundle = Path("build/national-handoff.json")
    require(hashfile(bundle) == BUNDLE, "unrecognized website bundle")
    manifest = json.loads(bundle.read_bytes())
    ref = json.loads(Path("build/national-release-map.json").read_bytes())["states"]
    catalog = DEST / "index.json"
    require(hashfile(catalog) == manifest["catalog_sha256"], "catalog digest")
    index = json.loads(catalog.read_bytes())
    expected = set(json.loads(Path("site/us/data/states.json").read_bytes())) - {"WA"}
    require(
        len(expected) == 50
        and expected == set(index["states"]) == set(manifest["states"]) == set(ref),
        "market scope",
    )
    scan = Scan(
        set(json.loads(Path("build/hf-wa/deny.json").read_bytes())) - {"gold", "lab"}
    )
    scan.walk(manifest)
    scan.walk(index)
    with duckdb.connect(config=CONFIG) as db:
        directory = directory_check(db, scan, expected)
    print("Medicaid", directory, flush=True)
    counts = {}
    for state, info in manifest["states"].items():
        path = CANDIDATES / info["sha256"][:16] / state
        require(
            hashfile(path / "web/index.json") == info["sha256"], state + " price index"
        )
        require(
            all(
                BILLING.fullmatch(k)
                for k in json.loads((path / "web/index.json").read_bytes())["codes"]
            ),
            state + " code scope",
        )
        prefix = info["prices"].removesuffix("index.json")
        staged = CACHE / ref[state]["private_revision"] / prefix
        snapshot = json.loads((staged / "snapshot.json").read_bytes())
        require(
            snapshot["website"] == prefix
            and set(snapshot["sha256"])
            == {"plans.parquet", "prices.parquet", "providers.parquet", "README.md"},
            state + " receipt",
        )
        for file, digest in snapshot["sha256"].items():
            require(
                hashfile((staged if file == "README.md" else path) / file) == digest,
                state + " " + file,
            )
        with duckdb.connect(config=CONFIG) as db:
            catalog_check(db, state, index["states"][state]["sha256"], scan)
            counts[state] = check(db, path, scan)
        require(counts[state] == snapshot["counts"], state + " count mismatch")
        print(state, counts[state]["prices"], flush=True)
    return {
        "bundle": BUNDLE,
        "catalog": VERSION,
        "directory": directory,
        "markets": counts,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True))

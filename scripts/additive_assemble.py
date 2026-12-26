"""Package additive state exports, leaving every pinned parent object untouched."""

import argparse
import hashlib
import json
from pathlib import Path

from scripts.additive_baseline import PIN, REV, digest, save
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

TABLES = {
    "catalog": "listings.parquet",
    "prices": "participation.parquet",
    "supplement": "supplement.parquet",
}


def encode(x):
    return json.dumps(
        x, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def checksum(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_parent(out, receipt_hash):
    p = out / "baseline.json"
    require(checksum(p) == receipt_hash, "Changed inventory")
    r = json.loads(p.read_bytes())
    require((r["bundle"], r["revision"]) == (PIN, REV), "Wrong release")
    for name, (size, sha) in r["files"].items():
        f = out / name
        require(
            f.resolve() == f and f.stat().st_size == size and checksum(f) == sha,
            "Parent changed " + name,
        )
    return r


def assemble(out, receipt_hash, exports):
    base = verify_parent(out, receipt_hash)
    tables = {}
    lookup = {}
    pending = []
    pins = {}
    for kind, (folder, pin) in exports.items():
        name = TABLES[kind]
        path = folder / "manifest.json"
        require(checksum(path) == pin, "Changed " + kind)
        m = json.loads(path.read_bytes())
        pins[kind] = pin
        for state, s in m["states"].items():
            require(
                state in base["counts"]
                and state != "WA"
                and len(state) == 2
                and s["parquet"] == f"{state}/{name}",
                state,
            )
            key = s["parquet"]
            tables.setdefault(state, {})[name] = m["files"][key]
            pending.append(("library", key, folder / key, m["files"][key]))
            for county, info in s["counties"].items():
                key = info["path"]
                require(
                    len(county) == 5
                    and county.isdigit()
                    and key == f"{state}/{county}.json.gz"
                    and m["files"][key] == info["sha256"]
                    and (folder / key).stat().st_size == info["bytes"],
                    "Invalid county " + key,
                )
                entry = lookup.setdefault(state, {}).setdefault(county, {})
                entry[kind] = [info["rows"], info["bytes"], info["sha256"]]
                pending.append(("web", kind + "/" + key, folder / key, info["sha256"]))

    index = encode({"schema": 1, "parent": PIN, "states": lookup, "inputs": pins})
    version = "additions-" + digest(index)
    web = out / "r2/releases" / version
    additions = {}
    for target, key, path, sha in pending:
        dst = web if target == "web" else out / "library"
        relative = str((dst / key).relative_to(out))
        require(relative not in base["files"], "Shadowed parent")
        additions[relative] = save(dst, key, path.read_bytes(), sha)
    for state, files in tables.items():
        b = encode({"schema": 1, "state": state, "sha256": files})
        key = state + "/additions.json"
        additions["library/" + key] = save(out / "library", key, b, digest(b))
    additions[f"r2/releases/{version}/index.json"] = save(
        web, "index.json", index, digest(index)
    )
    report = {
        "schema": 1,
        "baseline": receipt_hash,
        "version": version,
        "inputs": pins,
        "added_files": additions,
        "preserved_files": len(base["files"]),
        "preserved_records": base["counts"],
    }
    b = encode(report)
    save(out, "candidate.json", b, digest(b))
    print(version, digest(b), len(additions), sum(x[0] for x in additions.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("baseline_sha")
    for k in TABLES:
        parser.add_argument("--" + k, nargs=2, required=True, metavar=("DIR", "SHA"))
    args = parser.parse_args()
    with reservation(10_000_000_000):
        assemble(
            data_directory(args.root),
            args.baseline_sha,
            {k: (Path(f), pin) for k in TABLES for f, pin in [getattr(args, k)]},
        )

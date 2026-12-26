"""Materialize a local release root from the live immutable public graph. No publication."""

import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

import duckdb

from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PIN = "7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65"
BUNDLE = "releases/marketplace-bundle-2026.12.20." + PIN[:16] + "/index.json"
REV = "a80bac81c8772bd772cc36fe568fc6b5007e7f9e"
HF = "https://huggingface.co/"
REPO = "benefitpredict/rates"


def public(url):
    return subprocess.check_output(
        ["curl", "-fsS", "--max-time", "45", "--max-filesize", "3000000", url]
    )


def digest(b):
    return hashlib.sha256(b).hexdigest()


def verify_hf(key, data, remote):
    info = remote[key]
    require(len(data) == info["size"], "size " + key)
    if info.get("lfs"):
        require(digest(data) == info["lfs"]["sha256"], "lfs " + key)
    else:
        require(
            hashlib.sha1(
                f"blob {len(data)}\0".encode() + data, usedforsecurity=False
            ).hexdigest()
            == info["blobId"],
            "git " + key,
        )


def save(base, key, b, sha):
    dst = base / key
    require(
        digest(b) == sha
        and dst.resolve().is_relative_to(base)
        and not dst.is_symlink(),
        "Invalid file " + key,
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        with dst.open("xb") as f:
            f.write(b)
    with dst.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == sha, "copy " + key)
    return [len(b), sha]


def build(root, out):
    start = time.monotonic()
    data = public("https://data.benefitpredict.org/" + BUNDLE)
    info = json.loads(public(HF + "api/datasets/" + REPO + "?blobs=true"))
    require(info["sha"] == REV and digest(data) == PIN, "Published baseline changed")
    remote = {r["rfilename"]: r for r in info["siblings"]}
    graph = json.loads(data)
    files = {}
    counts = {}

    def web(key, b, sha):
        files["r2/" + key] = save(out / "r2", key, b, sha)

    def library(key, b):
        verify_hf(key, b, remote)
        files["library/" + key] = save(out / "library", key, b, digest(b))

    web(BUNDLE, data, PIN)
    library("marketplace/bundle.json", data)
    cat = root / "staging/marketplace-2026.12.20.1"
    broad = root / "staging/broad-20261223"
    c = (cat / "index.json").read_bytes()
    web(graph["catalog"], c, graph["catalog_sha256"])
    library("marketplace/index.json", c)
    catalog = json.loads(c)["states"]
    require(
        len(catalog) == 50 and set(catalog) == set(graph["states"]), "catalog scope"
    )
    for key in sorted(remote):
        st, name = key.split("/", 1) if "/" in key else ("", key)
        if key in ("marketplace/bundle.json", "marketplace/index.json"):
            continue
        if st == "WA":
            p = root / "compact/broad-20261223/published-WA" / name
        elif st == "medicaid":
            p = root / "staging/medicaid-directory-2026.12.20.1" / name
        elif st == "marketplace":
            p = cat / name
        elif st in catalog:
            p = (
                cat / st / name
                if name in ("catalog.parquet", "counties.json")
                else broad
                / ("release" if name.endswith(".parquet") else "public")
                / st
                / name
            )
        else:
            require(key in ("README.md", ".gitattributes"), "unexpected " + key)
            library(key, public(HF + "datasets/" + REPO + "/raw/" + REV + "/" + key))
            continue
        library(key, p.read_bytes())

    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0B"}) as db:
        for st, entry in graph["states"].items():
            folder = broad / "public" / st
            web(
                entry["catalog"],
                (cat / st / "catalog.json.gz").read_bytes(),
                catalog[st]["sha256"]["catalog.json.gz"],
            )
            raw = (folder / "index.json").read_bytes()
            web(entry["prices"], raw, entry["sha256"])
            idx = json.loads(raw)
            prefix = entry["prices"].removesuffix("index.json")
            require(
                idx["state"] == st
                and idx["format"] == "blocks-1"
                and entry["codes"] == len(idx["parts"]),
                "index " + st,
            )
            for name, (_, sha) in idx["tables"].items():
                key = name + ".json.gz"
                web(prefix + key, (folder / key).read_bytes(), sha)
            for i, sha in enumerate(idx["blocks"]):
                key = f"part-{i}.json.gz"
                web(prefix + key, (folder / key).read_bytes(), sha)
            counts[st] = {"code_lookups": len(idx["parts"])}
            print(st, len(files), flush=True)
        for p in sorted((out / "library").glob("*/*.parquet")):
            counts.setdefault(p.parent.name, {})[p.stem] = db.execute(
                "select count(*) from read_parquet(?)", [str(p)]
            ).fetchone()[0]
    result = {
        "revision": REV,
        "bundle": PIN,
        "files": files,
        "counts": counts,
        "elapsed": time.monotonic() - start,
    }
    (out / "baseline.json").write_text(json.dumps(result, indent=2, sort_keys=True))
    print(len(files), sum(e[0] for e in files.values()), result["elapsed"])


if __name__ == "__main__":
    with reservation(32_000_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="additive-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        print(out, flush=True)
        build(root, out)

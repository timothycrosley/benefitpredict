"""Fetch pinned public serving packs for Washington joins only."""

import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.wa_ratecommons import REV, ROOT, guard

BASE = ROOT / "provider"
REVS = {
    "cigna": REV,
    "aetna": "a8aa2e0118dd667ed19ef44e0a481424f27a9ebc",
    "uhc": "bdb593243ee30f86161433ecb15ecaf1f6d6180f",
    "bcbs": "1dc5f462ae0a773328b1353d2092e472b0965ff7",
    "anthem": "0a2044822ae0be4ba832d1735eb2e58e7cbdba3f",
}


def sources(payer):
    folder = BASE / payer
    folder.mkdir(exist_ok=True)
    file = folder / "manifest.json"
    if not file.exists():
        url = f"https://huggingface.co/api/datasets/ratecommons/{payer}/revision/{REVS[payer]}?blobs=true"
        file.write_bytes(
            subprocess.check_output(["curl", "-fsSL", "--retry", "4", url])
        )
    repo = json.loads(file.read_text())
    if repo["sha"] != REVS[payer]:
        raise ValueError(payer)
    for obj in repo["siblings"]:
        key = obj["rfilename"]
        if not key.startswith("serving/") or not key.endswith(".parquet"):
            continue
        if "state=" in key and "/state=WA/" not in key:
            continue
        if key.endswith("pg_network.parquet"):
            continue
        name = key.split("/")[1] + ".parquet" if "state=" in key else Path(key).name
        yield folder / name, key, obj["size"], obj["lfs"]["sha256"]


def fetch(item):
    path, key, size, sha = item
    guard()
    if BASE.resolve() != BASE or path.parent.resolve() != path.parent:
        raise ValueError(path)
    payer = path.parent.name
    tmp = path.with_suffix(".partial")
    if not path.exists():
        url = f"https://huggingface.co/datasets/ratecommons/{payer}/resolve/{REVS[payer]}/{key}"
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "6",
                "--speed-limit",
                "1024",
                "--speed-time",
                "120",
                "-C",
                "-",
                url,
                "-o",
                tmp,
            ],
            check=True,
        )
    with (path if path.exists() else tmp).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
            raise ValueError(path)
    if not path.exists():
        tmp.rename(path)
    print(payer, path.name, size, flush=True)


if __name__ == "__main__":
    import shutil

    guard()
    BASE.mkdir(exist_ok=True)
    files = [item for payer in REVS for item in sources(payer)]
    if shutil.disk_usage(BASE).free < 650_000_000_000 + sum(f[2] for f in files):
        raise RuntimeError("Insufficient scratch and reserve")
    files.sort(
        key=lambda f: (f[2] > 100000000, list(REVS).index(f[0].parent.name), f[2])
    )
    print(len(files), sum(f[2] for f in files), flush=True)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, files))

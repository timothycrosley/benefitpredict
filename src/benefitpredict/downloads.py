"""Explicit downloads of immutable public BenefitPredict releases."""

import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from .dataset import Dataset, _addition_hashes, _verify_addition

_MARKETS = """AK AL AR AZ CA CO CT DC DE FL GA HI IA ID IL IN KS KY LA MA MD ME
MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI
WV WY"""
STATES = tuple(_MARKETS.split())
REVISION = "a80bac81c8772bd772cc36fe568fc6b5007e7f9e"
_REPO = "benefitpredict/rates"


def _files(state):
    if state == "medicaid":
        return ("directory.parquet", "directory.json")
    common = ("plans.parquet", "prices.parquet", "providers.parquet")
    if state == "WA":
        return common
    return common + ("catalog.parquet", "counties.json", "snapshot.json")


def _location(state, cache_dir, revision):
    state = state.strip().upper()
    if state == "MEDICAID":
        state = "medicaid"
    elif state not in STATES:
        raise ValueError("Use a US state abbreviation, DC or medicaid")
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Pass a full 40-character dataset commit ID")
    root = (
        cache_dir
        or os.getenv("BENEFITPREDICT_CACHE")
        or Path.home() / ".cache" / "benefitpredict"
    )
    return Path(root).expanduser().resolve() / revision / state


def _complete(folder):
    return all((folder / name).is_file() for name in _files(folder.name))


def cached_states(*, cache_dir=None, revision: str = REVISION) -> tuple[str, ...]:
    """List locally available markets for this revision without network access."""
    return tuple(s for s in STATES if _complete(_location(s, cache_dir, revision)))


def load(state: str, *, cache_dir=None, revision: str = REVISION) -> Dataset:
    """Open a previously downloaded state or Medicaid directory offline."""
    folder = _location(state, cache_dir, revision)
    if not _complete(folder):
        raise FileNotFoundError(
            f"No complete dataset at {folder}. Run download({folder.name!r}) first."
        )
    return Dataset(folder)


def _fetch(path, revision, key, info):
    size = info["size"]
    if info.get("lfs"):
        digest = hashlib.sha256()
        expected = info["lfs"]["sha256"]
    else:
        # Ordinary Git files include the object header in their blob ID.
        digest = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)
        expected = info["blobId"]
    url = f"https://huggingface.co/datasets/{_REPO}/resolve/{revision}/{key}"
    with urlopen(url, timeout=90) as response, path.open("xb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
            digest.update(chunk)
    if path.stat().st_size != size or digest.hexdigest() != expected:
        raise ValueError(f"Download integrity check failed for {key}")


def download(state: str, *, cache_dir=None, revision: str = REVISION) -> Dataset:
    """Fetch a public market or 'medicaid' once. Reuse complete cached releases."""
    folder = _location(state, cache_dir, revision)
    if _complete(folder):
        return Dataset(folder)
    if folder.exists():
        raise FileExistsError(
            f"Incomplete cache at {folder}. Move it aside or choose another cache_dir."
        )
    url = f"https://huggingface.co/api/datasets/{_REPO}/revision/{revision}?blobs=true"
    with urlopen(url, timeout=30) as response:
        manifest = json.load(response)
    if manifest["sha"] != revision:
        raise ValueError("Unexpected dataset revision")
    inventory = {entry["rfilename"]: entry for entry in manifest["siblings"]}
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as scratch:
        for name in _files(folder.name):
            key = f"{folder.name}/{name}"
            _fetch(Path(scratch) / name, revision, key, inventory[key])
        if folder.name != "medicaid" and f"{folder.name}/additions.json" in inventory:
            tmp = Path(scratch)
            key = f"{folder.name}/additions.json"
            _fetch(tmp / "additions.json", revision, key, inventory[key])
            hashes = _addition_hashes(tmp, folder.name)
            for name, checksum in sorted(hashes.items()):
                key = f"{folder.name}/{name}"
                if key not in inventory:
                    raise ValueError(f"Missing declared addition {key}")
                _fetch(tmp / name, revision, key, inventory[key])
                _verify_addition(tmp / name, checksum)
        try:
            Path(scratch).rename(folder)
        except OSError:
            if not _complete(folder):  # Another process may have finished first.
                raise
    return Dataset(folder)

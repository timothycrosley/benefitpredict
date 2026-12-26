"""Read-only release check for the public Python dataset.

--local checks private candidate bytes. --staged checks an explicit public
commit before updating downloads.py. Only --published checks the SDK pin.
Uses the Python standard library so CI can fail before building packages.
"""

import argparse
import ast
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen

PARENT = "a80bac81c8772bd772cc36fe568fc6b5007e7f9e"
CANDIDATE = "4ed5d9439d4d79cd82c0303d4cd667dc90e63de53ef556f833057329478b33f3"
REPO = "benefitpredict/rates"
HERE = Path(__file__).resolve().parent
READER = HERE.parent / "src/benefitpredict/downloads.py"
RECEIPT = HERE / "additive_hf.json"
RECEIPT_SHA = "0d7d848d9b235c84f36abd0cdc01a884c4e3187918a05a881c0607570258e411"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pinned(path, expected):
    raw = path.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == expected, f"Unexpected digest for {path}"
    )
    return json.loads(raw)


def local_receipt(root):
    """Derive both HF storage identities from the exact approved supplemental bytes."""
    manifest = pinned(root / "candidate.json", CANDIDATE)
    files = {}
    for path, (size, sha) in manifest["added_files"].items():
        if not path.startswith("library/"):
            continue
        raw = (root / path).read_bytes()
        require(len(raw) == size and hashlib.sha256(raw).hexdigest() == sha, path)
        blob = hashlib.sha1(f"blob {size}\0".encode() + raw, usedforsecurity=False)
        files[path.removeprefix("library/")] = [size, sha, blob.hexdigest()]
    require(len(files) == 116, "Incomplete candidate library")
    return {"candidate_sha256": CANDIDATE, "files": files}


def sdk_revision():
    # Do not import the SDK or DuckDB in the publication check.
    values = {}
    for node in ast.parse(READER.read_bytes()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", "")
            if name in ("REVISION", "_REPO"):
                require(name not in values, f"Ambiguous {name}")
                values[name] = ast.literal_eval(node.value)
    require(values.get("_REPO") == REPO, "Unexpected SDK dataset")
    return values["REVISION"]


def metadata(revision):
    url = f"https://huggingface.co/api/datasets/{REPO}/revision/{revision}?blobs=true"
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def inventory(revision):
    data = metadata(revision)
    require(data["sha"] == revision and data["id"] == REPO, "Wrong dataset revision")
    require(data["private"] is False and not data.get("gated"), "Dataset is restricted")
    result = {}
    for entry in data["siblings"]:
        key, size = entry["rfilename"], entry["size"]
        require(key not in result, f"Duplicate path {key}")
        require(type(size) is int and size >= 0, f"Invalid size for {key}")
        lfs = entry.get("lfs")
        if lfs is not None:
            require(lfs["size"] == size, f"LFS size mismatch for {key}")
            digest, length = lfs["sha256"], 64
        else:
            digest, length = entry["blobId"], 40
        require(
            re.fullmatch(rf"[a-f0-9]{{{length}}}", digest), f"Invalid hash for {key}"
        )
        result[key] = size, digest
    return result


def check_remote(revision, files):
    require(re.fullmatch("[a-f0-9]{40}", revision), "Expected a full commit SHA")
    require(revision != PARENT, "The SDK still references the pre-additions release")
    old = inventory(PARENT)
    new = inventory(revision)
    require(
        len(old) == 360 and not old.keys() & files.keys(), "Unexpected parent inventory"
    )
    expected = old.keys() | files.keys()
    require(
        new.keys() == expected,
        f"Missing or unexpected paths: {sorted(new.keys() ^ expected)[:5]}",
    )
    for key, identity in old.items():
        # The repository card can describe the new release.
        if key != "README.md":
            require(new[key] == identity, f"Parent object changed: {key}")
    for key, (size, sha, git) in files.items():
        require(
            new[key] in ((size, sha), (size, git)), f"Wrong supplemental bytes: {key}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", type=Path, metavar="CANDIDATE_ROOT")
    mode.add_argument("--staged", metavar="PUBLIC_COMMIT")
    mode.add_argument("--published", action="store_true")
    args = parser.parse_args()
    receipt = pinned(RECEIPT, RECEIPT_SHA)
    require(receipt["candidate_sha256"] == CANDIDATE, "Wrong library receipt")
    if args.local:
        require(local_receipt(args.local) == receipt, "Local inventory mismatch")
        print("Verified local supplemental library against the approved candidate")
    else:
        revision = sdk_revision() if args.published else args.staged
        check_remote(revision, receipt["files"])
        print(f"Verified {REPO}@{revision} and {len(receipt['files'])} additions")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise SystemExit(f"Dataset release blocked: {exc}") from exc

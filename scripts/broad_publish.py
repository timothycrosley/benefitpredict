"""Publish only immutable web objects. The calculator pin changes separately."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.broad_web import WEB
from scripts.national_breadth import STAGE, baseline
from scripts.national_catalog import encode
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.r2_publish import BUCKET, client
from scripts.wa_scan import BILLING
from scripts.wa_storage import CHECK

REPORT = Path("build/broad23/r2")
ORIGIN = "https://data.benefitpredict.org/"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def state_files(state):
    folder = WEB / state
    entry = json.loads((folder / "entry.json").read_bytes())
    digest = hashfile(folder / "index.json")
    prefix = f"releases/marketplace-prices-2026.12.20.{digest[:16]}/{state}/"
    source = STAGE / state
    snapshot = json.loads((folder / "snapshot.json").read_bytes())
    require(
        entry["prices"] == prefix + "index.json"
        and digest == entry["sha256"]
        and entry["catalog"] == baseline()["states"][state]["catalog"]
        and snapshot["website"] == prefix,
        "state pointer",
    )
    info = json.loads((folder / "index.json").read_bytes())
    require(info["state"] == state and info["format"] == "blocks-1", "state index")
    require(
        set(snapshot["sha256"])
        == {"README.md", "plans.parquet", "providers.parquet", "prices.parquet"},
        "file set",
    )
    for name, expected in snapshot["sha256"].items():
        require(
            hashfile((folder if name == "README.md" else source) / name) == expected,
            "snapshot file " + name,
        )
    counts = snapshot["counts"]
    require(
        len(info["codes"]) == counts["codes"] == entry["codes"]
        and set(info["codes"]) == set(info["parts"]),
        "code coverage",
    )
    require(
        all(
            BILLING.fullmatch(k) and group in info["groups"]
            for k, group in info["codes"].items()
        ),
        "code scope",
    )
    require(
        sum(n for n, i in info["parts"].values()) == counts["prices"]
        and {i for n, i in info["parts"].values()} == set(range(len(info["blocks"]))),
        "price coverage",
    )
    files = {f"part-{i}.json.gz": digest for i, digest in enumerate(info["blocks"])}
    for name in ("providers", "plans"):
        n, checksum = info["tables"][name]
        require(counts[name] == n, name)
        files[name + ".json.gz"] = checksum
    for name, checksum in files.items():
        require(hashfile(folder / name) == checksum, "changed web object " + name)
    return entry, prefix, files


def public(key, expected):
    origin = "https://benefitpredict.org"
    request = urllib.request.Request(
        ORIGIN + key, headers={"User-Agent": "Mozilla/5.0", "Origin": origin}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        require(
            response.geturl() == ORIGIN + key
            and response.headers.get("Access-Control-Allow-Origin") in (origin, "*")
            and sha(response.read()) == expected,
            "public read-back " + key,
        )


def put(c, key, body):
    from botocore.exceptions import ClientError

    try:
        c.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=body,
            IfNoneMatch="*",
            ContentType="application/gzip"
            if key.endswith(".gz")
            else "application/json",
            CacheControl="public, max-age=31536000, immutable",
        )
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
            raise
    response = c.get_object(Bucket=BUCKET, Key=key)
    require(
        response["Body"].read() == body
        and "immutable" in response["CacheControl"]
        and not response.get("ContentEncoding"),
        "immutable read-back " + key,
    )


def distribute(c, state, entry, prefix, files):
    folder = WEB / state

    def ship(pair):
        name, expected = pair
        body = (folder / name).read_bytes()
        require(sha(body) == expected, name)
        put(c, prefix + name, body)

    with ThreadPoolExecutor(16) as pool:
        for count, _ in enumerate(pool.map(ship, files.items()), 1):
            if count % 500 == 0:
                print(state, count, "of", len(files), flush=True)
    ship(("index.json", entry["sha256"]))
    public(entry["prices"], entry["sha256"])
    public(prefix + "part-0.json.gz", files["part-0.json.gz"])
    (REPORT / state).write_bytes(encode(entry))
    print("Verified", state, len(files) + 1, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("states", nargs="*")
    args = parser.parse_args()
    root = baseline()
    pending = args.states or list(root["states"])
    require(set(pending) <= set(root["states"]), "market list")
    subprocess.run(["bash", "-ec", CHECK], check=True)
    c = None
    if args.upload:
        subprocess.run([sys.executable, "scripts/check_pages.py"], check=True)
        REPORT.mkdir(parents=True, exist_ok=True)
        c = client()
    while pending:
        missing = []
        for state in pending:
            if not (WEB / state / "entry.json").is_file():
                missing.append(state)
                continue
            entry, prefix, files = state_files(state)
            receipt = REPORT / state
            if not args.upload:
                print("Checked", state, len(files) + 1)
            elif not receipt.exists() or receipt.read_bytes() != encode(entry):
                distribute(c, state, entry, prefix, files)
            else:
                public(entry["prices"], entry["sha256"])
            root["states"][state] = entry
        require(not missing or args.follow, "missing " + str(missing))
        if missing:
            time.sleep(15)
        pending = missing
    if args.states and set(args.states) != set(root["states"]):
        return
    body = encode(root)
    key = "releases/marketplace-bundle-2026.12.20." + sha(body)[:16] + "/index.json"
    if args.upload:
        from scripts.care_refresh import record, refresh

        pin = refresh(body)
        put(c, key, body)
        public(key, sha(body))
        record(pin)
        (REPORT / "bundle.json").write_bytes(body)
    print(key, sha(body), flush=True)


if __name__ == "__main__":
    main()

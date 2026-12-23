"""Upload a verified frozen national split. Never overwrite an existing object."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re

from scripts import check_pages, r2_publish, us_static_r2 as split


def publish(name, upload):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("Invalid candidate")
    root = split.BUILD / name
    check_pages.check(split.SITE)
    version, raw = split.manifest(split.SITE)
    split.verify(split.SITE, root, version, raw)
    prefix = f"releases/{version}/"
    entries = json.loads(raw)
    storage = r2_publish.client()
    bucket = r2_publish.BUCKET
    cache = "public, max-age=31536000, immutable"
    existing = {
        obj["Key"] for page in storage.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
        for obj in page.get("Contents", [])
    }
    if existing - {prefix + path for path in [*entries, "manifest.json"]}:
        raise ValueError("Unexpected objects under release prefix")

    def transfer(path):
        key = prefix + path
        if upload and key not in existing:
            body = raw if path == "manifest.json" else (root / "r2" / key).read_bytes()
            if path != "manifest.json" and hashlib.sha256(body).hexdigest() != entries[path][1]:
                raise ValueError(path)
            json.loads(body.decode(), parse_constant=r2_publish.reject_constant)
            try:
                storage.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch="*",
                                   ContentType="application/json", CacheControl=cache)
            except storage.exceptions.ClientError as exc:
                if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                    raise
        result = storage.get_object(Bucket=bucket, Key=key)
        data = result["Body"].read()
        if result["ContentType"] != "application/json" or result["CacheControl"] != cache:
            raise ValueError(f"Metadata mismatch: {key}")
        if path == "manifest.json":
            if data != raw:
                raise ValueError("Manifest mismatch")
        elif [len(data), hashlib.sha256(data).hexdigest()] != entries[path]:
            raise ValueError(f"Content mismatch: {key}")

    print(f"{len(existing)} objects already present", flush=True)
    with ThreadPoolExecutor(40) as pool:
        for count, _ in enumerate(pool.map(transfer, entries), 1):
            if count % 1000 == 0:
                print(f"Verified {count:,} objects", flush=True)
    transfer("manifest.json")
    print(f"Verified {len(entries):,} objects and manifest under {prefix}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    publish(args.name, args.upload)

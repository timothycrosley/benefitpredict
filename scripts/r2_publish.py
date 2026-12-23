# /// script
# dependencies = ["boto3>=1.36,<2"]
# ///
"""Publish individual approved website JSON files to versioned R2 paths.

Run python3 scripts/r2_publish.py check to verify credentials.
Preview with python3 scripts/r2_publish.py put FILE.json VERSION WA/99213.json.
Before adding --upload, validate the release per docs/publication-standard.md,
run python3 scripts/check_pages.py and obtain owner approval. JSON parsing
alone cannot verify licensing, privacy or release eligibility.

Local config is a mode 600 JSON object containing account (Cloudflare account
ID), id (R2 access key ID) and secret (R2 secret access key). Keep it out of Git.
"""

import argparse
import json
import re
from pathlib import Path

BUCKET = "benefitpredict-data"
CONFIG = Path.home() / ".config/benefitpredict/r2.json"


def client():
    import boto3
    from botocore.config import Config

    if CONFIG.stat().st_mode & 0o077:
        raise PermissionError(f"Restrict {CONFIG} to mode 600")
    auth = json.loads(CONFIG.read_text())
    if not re.fullmatch("[0-9a-f]{32}", auth["account"]):
        raise ValueError("Invalid R2 account ID")
    return boto3.client(
        "s3",
        endpoint_url=f"https://{auth['account']}.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id=auth["id"],
        aws_secret_access_key=auth["secret"],
        config=Config(signature_version="s3v4", request_checksum_calculation="when_required"),
    )


def reject_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def publish(source: Path, version: str, name: str, *, upload=False):
    """Only call with upload=True after validation and owner approval."""
    for part in [version, *name.split("/")]:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", part):
            raise ValueError("Invalid release or object path")
    if source.suffix != ".json" or not name.endswith(".json"):
        raise ValueError("Expected a JSON file and JSON object name")
    if source.resolve() == CONFIG.resolve():
        raise ValueError("Cannot publish credentials")
    body = source.read_bytes()
    json.loads(body.decode("utf-8"), parse_constant=reject_constant)
    key = f"releases/{version}/{name}"
    url = f"https://data.benefitpredict.org/{key}"
    if upload:
        client().put_object(
            Bucket=BUCKET, Key=key, Body=body, IfNoneMatch="*",
            ContentType="application/json",
            CacheControl="public, max-age=31536000, immutable",
        )
    print("Uploaded" if upload else "Dry run", url, len(body), "bytes")


RELEASE_TYPES = {".json.gz": "application/gzip", ".html": "text/html; charset=utf-8"}


def release(website: Path, version: str, *, upload=False, wa_export=None):
    """Upload a checked release website tree to releases/<version>/WA/.

    Every .json.gz must decompress to valid JSON; only the release's own
    index.html and sources.html may be HTML. Objects are immutable: an existing
    key is never overwritten. Only call with upload=True after validation and
    owner approval."""
    import gzip

    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", version):
        raise ValueError("Invalid release")
    files = sorted(p for p in website.rglob("*") if p.is_file())
    plan = []
    for path in files:
        name = path.relative_to(website).as_posix()
        if path.is_symlink() or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", x) for x in name.split("/")):
            raise ValueError(f"Invalid object path {name}")
        kind = next((t for s, t in RELEASE_TYPES.items() if name.endswith(s)), None)
        body = path.read_bytes()
        if kind is None or (kind.startswith("text/html") and name not in ("index.html", "sources.html")):
            raise ValueError(f"Unexpected file {name}")
        if name.endswith(".json.gz"):
            json.loads(gzip.decompress(body).decode("utf-8"), parse_constant=reject_constant)
        plan.append((f"releases/{version}/WA/{name}", body, kind))
    total = sum(len(b) for _, b, _ in plan)
    print(("Uploading" if upload else "Dry run"), len(plan), "objects,", total, "bytes to",
          f"https://data.benefitpredict.org/releases/{version}/WA/")
    if not upload:
        return
    from concurrent.futures import ThreadPoolExecutor

    if wa_export is None:
        raise ValueError("Full WA uploads require --wa-export from scripts.wa_hf")
    from scripts.broad_publish import REPORT
    from scripts.care_refresh import refresh, record
    from botocore.exceptions import ClientError

    if not re.fullmatch(r"wa-[0-9]+(?:[.][0-9]+)+", version):
        raise ValueError("Expected a versioned WA pricing release")
    pin = refresh((REPORT / "bundle.json").read_bytes(), washington=(version, website, wa_export))
    c = client()

    def put(item):
        key, body, kind = item
        try:
            c.put_object(Bucket=BUCKET, Key=key, Body=body, IfNoneMatch="*", ContentType=kind,
                         CacheControl="public, max-age=31536000, immutable")
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
        result = c.get_object(Bucket=BUCKET, Key=key)
        if result["Body"].read() != body or result["ContentType"] != kind:
            raise ValueError("WA read-back mismatch " + key)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(put, plan))
    record(pin)
    print("Uploaded", len(plan), "objects")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="Verify access without writing")
    put = commands.add_parser("put", help="Preview a single JSON file")
    put.add_argument("source", type=Path)
    put.add_argument("version")
    put.add_argument("name", help="Relative path such as WA/99213.json")
    put.add_argument("--upload", action="store_true", help="Publish publicly after owner approval")
    rel = commands.add_parser("release", help="Preview or upload a checked WA release website tree")
    rel.add_argument("website", type=Path)
    rel.add_argument("version", help="Release name such as wa-2026.12.16.1")
    rel.add_argument("--wa-export", type=Path, help="Verified scripts.wa_hf output directory")
    rel.add_argument("--upload", action="store_true", help="Publish publicly after owner approval")
    args = parser.parse_args()
    if args.command == "check":
        result = client().list_objects_v2(Bucket=BUCKET, MaxKeys=1)
        print(BUCKET, "accessible,", "nonempty" if result["KeyCount"] else "empty")
    elif args.command == "release":
        release(args.website, args.version, upload=args.upload, wa_export=args.wa_export)
    else:
        publish(args.source, args.version, args.name, upload=args.upload)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()

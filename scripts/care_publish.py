"""Publish the validated homepage snapshot and walkthroughs, without replacing objects."""

import argparse
import hashlib
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

PREFIX = "releases/care-2026.12.23.4/"
DIGEST = "d73d52f35ff4f53c914409dc769c4b1290dbf05c653f193cb695a728fc57ef96"
TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".vtt": "text/vtt", ".json": "application/json"}
MEDIA = [f"tutorials/{clip}.{ext}" for clip in ("Computer-to-iPhone", "iPhone-only")
         for ext in ("mp4", "webm", "vtt")]
SAMPLES = ["US/all.json", "US/LABELS.json", "US/73721.json", "US/53033/all.json"]


def fingerprint(data):
    return [len(data), hashlib.sha256(data).hexdigest()]


def inventory():
    root = Path("build/care-scoped/US")
    codes = json.loads((root / "LABELS.json").read_bytes())["codes"]
    counties = {line.split("|")[3] for line in Path("site/zip-areas.txt").read_text().splitlines()}
    names = {f"{code}.json" for code in [*codes, "LABELS", "all"]}
    names.update(f"{fips}/all.json" for fips in counties)
    if len(names) != 22950 or names != {str(p.relative_to(root)) for p in root.rglob("*.json")}:
        raise ValueError("Unexpected care file set")
    files = {name: Path("build/iphone") / Path(name).name for name in MEDIA}
    for name in sorted(names):
        if not re.fullmatch(r"(all|[A-Z0-9-]+|[0-9]{5}/all)\.json", name):
            raise ValueError(name)
        files["US/" + name] = root / name
    for path in files.values():
        if path.is_symlink() or path.parent.is_symlink() or not path.stat().st_size:
            raise ValueError(path)
    return files


def validate(files):
    entries = {name: fingerprint(path.read_bytes()) for name, path in files.items()}
    raw = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != DIGEST:
        raise ValueError(f"Unexpected homepage inventory SHA-256 {digest}")
    return entries, raw


def upload():
    from scripts.wa_storage import CHECK
    from scripts.r2_publish import BUCKET, client
    from botocore.exceptions import ClientError

    subprocess.run(["bash", "-ec", CHECK], check=True)
    files = inventory()
    entries, raw = validate(files)
    s3 = client()

    def publish(name, data):
        obj = dict(Bucket=BUCKET, Key=PREFIX + name)
        mime = TYPES[Path(name).suffix]
        try:
            s3.put_object(**obj, Body=data, ContentType=mime, IfNoneMatch="*",
                          CacheControl="public, max-age=31536000, immutable")
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
        result = s3.get_object(**obj)
        if result["Body"].read() != data or result["ContentType"] != mime:
            raise ValueError(name)
        return fingerprint(data)

    def send(name):
        data = files[name].read_bytes()
        if fingerprint(data) != entries[name]:
            raise ValueError(f"Changed during upload: {name}")
        for attempt in range(5):
            try:
                return publish(name, data)
            except ValueError:
                raise
            except Exception:
                if attempt == 4:
                    raise
                time.sleep(2 ** attempt)

    with ThreadPoolExecutor(40) as pool:
        for i, _ in enumerate(pool.map(send, files), 1):
            if i % 500 == 0:
                print(i, flush=True)
    print("manifest", publish("manifest.json", raw))


def public_file(name):
    origin = "https://benefitpredict.org"
    url = f"https://data.benefitpredict.org/{PREFIX}{name}"
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Origin": origin})
    with urlopen(request, timeout=60) as response:
        if (response.url != url or response.headers.get_content_type() != TYPES[Path(name).suffix]
                or response.headers.get("Access-Control-Allow-Origin") not in (origin, "*")
                or "immutable" not in response.headers.get("Cache-Control", "")):
            raise ValueError(f"Unexpected public headers for {name}")
        return response.read()


def check_public():
    raw = public_file("manifest.json")
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Homepage release manifest mismatch")
    manifest = json.loads(raw)
    for name in SAMPLES + MEDIA:
        if fingerprint(public_file(name)) != manifest[name]:
            raise ValueError(f"Public content mismatch for {name}")
    print(f"Verified {len(manifest)}-file homepage manifest, sample data and both tutorials")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upload", action="store_true")
    mode.add_argument("--published", action="store_true")
    args = parser.parse_args()
    if args.upload:
        upload()
    elif args.published:
        check_public()
    else:
        entries, raw = validate(inventory())
        print(f"Verified {len(entries)} files against {DIGEST}")

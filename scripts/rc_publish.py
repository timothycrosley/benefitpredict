"""Publish only the verified national workplace website under its own immutable prefix."""

import argparse
import gzip
import hashlib
import http.client
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path

from scripts.r2_publish import BUCKET, client


def digest(body):
    return hashlib.sha256(body).hexdigest()


def inventory():
    from scripts.rc_static import BASE, WEB, check

    check()
    root = WEB.relative_to(BASE).as_posix() + "/"
    files = {}
    for line in (BASE / "SHA256SUMS").read_text().splitlines():
        sha, path = line.split("  ")
        if not path.startswith(root):
            raise ValueError(path)
        key = path[len(root) :]
        if not re.fullmatch(
            r"(?:expanded/(?:uhc|bcbs|aetna|cigna)/)?(?:index|[A-Z]{2}/(?:index|part-\d+|providers|\d{5}))\.json\.gz",
            key,
        ):
            raise ValueError(key)
        file = WEB / key
        if file.resolve() != file or key in files:
            raise ValueError(key)
        files[key] = [file.stat().st_size, sha]
    report = json.loads((BASE / "report.json").read_bytes())
    if (
        len(files) != report["objects"]
        or sum(n for n, _ in files.values()) != report["bytes"]
    ):
        raise ValueError("Incomplete release")
    raw = json.dumps(
        {"files": files, "summary": report}, sort_keys=True, separators=(",", ":")
    ).encode()
    return "releases/workplace-" + digest(raw) + "/US/", files, raw


ROOT = Path(__file__).resolve().parents[1]
HOST = "data.benefitpredict.org"
ORIGIN = "https://benefitpredict.org"


def public_request(connection, path, size=None):
    """Read a manifest or index, or verify a shard without transferring its body."""
    method = "GET" if size is None else "HEAD"
    headers = {"Origin": ORIGIN, "User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"}
    for attempt in range(4):
        try:
            connection.request(method, "/" + path, headers=headers)
            with connection.getresponse() as response:
                if response.status in (408, 429) or response.status >= 500:
                    raise OSError(f"HTTP {response.status} for {path}")
                if response.status != 200:
                    raise ValueError(f"HTTP {response.status} for {path}")
                meta = response.headers
                if (
                    meta.get_content_type() != "application/json"
                    or meta.get("Access-Control-Allow-Origin") not in (ORIGIN, "*")
                    or "immutable" not in meta.get("Cache-Control", "")
                    or (path.endswith(".gz") and meta.get("Content-Encoding") != "gzip")
                ):
                    raise ValueError("Unexpected public headers for " + path)
                if size is not None and int(meta.get("Content-Length", -1)) != size:
                    raise ValueError("Published size mismatch for " + path)
                body = response.read()
                if (
                    size is None
                    and not path.endswith(".gz")
                    and meta.get("Content-Encoding") == "gzip"
                ):
                    return gzip.decompress(body)
                return body
        except (OSError, http.client.HTTPException):
            connection.close()
            if attempt == 3:
                raise
            time.sleep(2**attempt)


def public_inventory(connection, prefix):
    raw = public_request(connection, prefix + "manifest.json")
    if digest(raw) != prefix.split("/")[1].split("-")[-1]:
        raise ValueError("Published manifest mismatch for " + prefix)
    manifest = json.loads(raw)
    files, reports = manifest["files"], manifest["summary"]
    if (
        len(files) != reports["objects"]
        or sum(v[0] for v in files.values()) != reports["bytes"]
    ):
        raise ValueError("Incomplete manifest for " + prefix)
    index = public_request(connection, prefix + "index.json.gz")
    if [len(index), digest(index)] != files["index.json.gz"]:
        raise ValueError("Published index mismatch for " + prefix)
    return files, reports, json.loads(gzip.decompress(index))


def check_published():
    """Pages runner check using public immutable URLs only, without local build data."""
    pin = json.loads((ROOT / "scripts/workplace_release.json").read_bytes())
    home = f"releases/workplace-home-{pin['digest']}/US/"
    site = ROOT / "site"
    if "/" + home not in (site / "care-pool.js").read_text():
        raise ValueError("Stale workplace homepage prefix")
    with closing(http.client.HTTPSConnection(HOST, timeout=30)) as connection:
        summaries, report, index = public_inventory(connection, home)
        if report != pin["summary"] or index["market"] != report["market"]:
            raise ValueError("Wrong workplace homepage release")
        provider = index["workplace"]
        if not re.fullmatch(r"releases/workplace-[0-9a-f]{64}/US/", provider) or (
            f"https://{HOST}/{provider}"
            not in (site / "us/workplace/data.js").read_text()
        ):
            raise ValueError("Stale workplace provider prefix")
        providers, _, _ = public_inventory(connection, provider)

    # Each worker reuses a connection. Stop issuing requests after a failed check.
    pending = iter(
        (prefix + name, info[0])
        for prefix, files in [(home, summaries), (provider, providers)]
        for name, info in files.items()
        if name != "index.json.gz"
    )
    lock = threading.Lock()
    stop = threading.Event()

    def verify():
        with closing(http.client.HTTPSConnection(HOST, timeout=30)) as connection:
            while not stop.is_set():
                with lock:
                    job = next(pending, None)
                if job is None:
                    return
                try:
                    public_request(connection, *job)
                except Exception:
                    stop.set()
                    raise

    with ThreadPoolExecutor(16) as pool:
        for task in as_completed([pool.submit(verify) for _ in range(16)]):
            task.result()
    print(
        f"Verified both workplace manifests and {len(providers) + len(summaries):,} public objects"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upload", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--published",
        action="store_true",
        help="Verify both public workplace releases for Pages",
    )
    parser.add_argument("--homepage", action="store_true")
    args = parser.parse_args()
    if args.published:
        if args.homepage:
            parser.error("--published already checks both releases")
        return check_published()
    from scripts.rc_static import WEB

    prefix, files, manifest = inventory()
    folder = WEB
    if args.homepage:
        from scripts.rc_pool import PUBLIC, STAGE

        folder = PUBLIC
        manifest = (STAGE / "manifest.json").read_bytes()
        pin = json.loads(Path("scripts/workplace_release.json").read_bytes())
        if (
            digest(manifest) != pin["digest"]
            or json.loads(manifest)["summary"] != pin["summary"]
        ):
            raise ValueError("Home release mismatch")
        files = json.loads(manifest)["files"]
        prefix = "releases/workplace-home-" + digest(manifest) + "/US/"
        for key in files:
            if (
                not re.fullmatch(
                    r"(?:index|[A-Z]{2}|county/\d{5}|rates/(?:all|[A-Z0-9]{5}|MS-DRG-\d{3}))\.json\.gz",
                    key,
                )
                or (folder / key).resolve() != folder / key
            ):
                raise ValueError(key)
    print(prefix, len(files), flush=True)
    if not (args.upload or args.check):
        return
    s3 = client()

    def transfer(key):
        body = manifest if key == "manifest.json" else (folder / key).read_bytes()
        if key != "manifest.json" and [len(body), digest(body)] != files[key]:
            raise ValueError(key)
        obj = {"Bucket": BUCKET, "Key": prefix + key}
        metadata = {
            "ContentType": "application/json",
            "CacheControl": "public, max-age=31536000, immutable",
        }
        if key.endswith(".gz"):
            metadata["ContentEncoding"] = "gzip"
        for attempt in range(6):
            try:
                if args.upload:
                    try:
                        s3.put_object(**obj, Body=body, IfNoneMatch="*", **metadata)
                    except Exception as exc:
                        if (
                            getattr(exc, "response", {})
                            .get("ResponseMetadata", {})
                            .get("HTTPStatusCode")
                            != 412
                        ):
                            raise
                got = s3.get_object(**obj)
                if got["Body"].read() != body or any(
                    got.get(k) != v for k, v in metadata.items()
                ):
                    raise ValueError("Readback mismatch " + key)
                return
            except ValueError:
                raise
            except Exception:
                if attempt == 5:
                    raise
                time.sleep(2**attempt)

    transfer("index.json.gz")
    with ThreadPoolExecutor(32) as pool:
        tasks = [pool.submit(transfer, k) for k in files if k != "index.json.gz"]
        try:
            for n, t in enumerate(as_completed(tasks), 2):
                t.result()
                if n % 500 == 0:
                    print(n, flush=True)
        finally:
            for t in tasks:
                t.cancel()
    transfer("manifest.json")
    print("Verified", len(files), "objects and manifest", flush=True)


if __name__ == "__main__":
    main()

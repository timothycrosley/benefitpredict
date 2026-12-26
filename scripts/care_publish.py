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

PIN = Path(__file__).with_name("care_release.json")
LEGACY = "care-2026.12.23.4"
LEGACY_DIGEST = "d73d52f35ff4f53c914409dc769c4b1290dbf05c653f193cb695a728fc57ef96"
TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".vtt": "text/vtt", ".json": "application/json"}
MEDIA = [f"tutorials/{clip}.{ext}" for clip in ("Computer-to-iPhone", "iPhone-only")
         for ext in ("mp4", "webm", "vtt")]
SAMPLES = ["US/all.json", "US/LABELS.json", "US/73721.json", "US/53033/all.json"]


def fingerprint(data):
    return [len(data), hashlib.sha256(data).hexdigest()]


def inventory(root, media=False):
    from scripts.wa_scan import BILLING
    codes = json.loads((root / "LABELS.json").read_bytes())["codes"]
    if not codes or any(not BILLING.fullmatch(k) for k in codes):
        raise ValueError("Invalid or empty service catalog")
    counties = {line.split("|")[3] for line in Path("site/zip-areas.txt").read_text().splitlines()}
    names = {f"{code}.json" for code in [*codes, "LABELS", "all"]}
    names.update(f"{fips}/all.json" for fips in counties)
    if names != {str(p.relative_to(root)) for p in root.rglob("*.json")}:
        raise ValueError("Unexpected care file set")
    files = {name: Path("build/iphone") / Path(name).name for name in MEDIA} if media else {}
    for name in sorted(names):
        if not re.fullmatch(r"(all|[A-Z0-9-]+|[0-9]{5}/all)\.json", name):
            raise ValueError(name)
        files["US/" + name] = root / name
    for path in files.values():
        if path.is_symlink() or path.parent.is_symlink() or not path.stat().st_size:
            raise ValueError(path)
    return files


def manifest(files, metadata):
    entries = {name: fingerprint(path.read_bytes()) for name, path in files.items()}
    body = entries if metadata is None else {"files": entries, "source": metadata}
    return entries, json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def upload(files, entries, raw, version):
    from scripts.wa_storage import CHECK
    from scripts.r2_publish import BUCKET, client

    subprocess.run(["bash", "-ec", CHECK], check=True)
    if version != "care-" + hashlib.sha256(raw).hexdigest() and (
            version != LEGACY or hashlib.sha256(raw).hexdigest() != LEGACY_DIGEST):
        raise ValueError("Incorrect immutable prefix")
    transfer(client(), BUCKET, files, entries, raw, version)


def transfer(s3, bucket, files, entries, raw, version):

    def publish(name, data):
        obj = dict(Bucket=bucket, Key=f"releases/{version}/{name}")
        mime = TYPES[Path(name).suffix]
        try:
            s3.put_object(**obj, Body=data, ContentType=mime, IfNoneMatch="*",
                          CacheControl="public, max-age=31536000, immutable")
        except Exception as error:
            status = getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status != 412:
                raise
        result = s3.get_object(**obj)
        if result["Body"].read() != data or result["ContentType"] != mime or (
                "immutable" not in result["CacheControl"] or result.get("ContentEncoding")):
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


def public_file(version, name):
    origin = "https://benefitpredict.org"
    url = f"https://data.benefitpredict.org/releases/{version}/{name}"
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Origin": origin})
    with urlopen(request, timeout=60) as response:
        if (response.url != url or response.headers.get_content_type() != TYPES[Path(name).suffix]
                or response.headers.get("Access-Control-Allow-Origin") not in (origin, "*")
                or "immutable" not in response.headers.get("Cache-Control", "")):
            raise ValueError(f"Unexpected public headers for {name}")
        return response.read()


def active():
    return json.loads(PIN.read_bytes())


def check_pins(pin):
    from scripts.national_home import render, update_states

    update_states(check=True)

    site = PIN.parents[1] / "site"
    html = (site / "index.html").read_text()
    if render(html, pin) != html:
        raise ValueError("Stale homepage metrics or release")
    js = (site / "app/releases.js").read_text()
    wa = (site / "wa/king/code-lookup.js").read_text()
    if (f"export const PIN = '{pin['bundle']}';" not in js
            or f".{pin['bundle'][:16]}/index.json" not in js
            or f'version: "{pin["wa"]}"' not in wa
            or f'/releases/{pin["wa"]}/WA/' not in wa):
        raise ValueError("Homepage and calculator pricing pins disagree. Refresh the complete release.")


def metadata(pin):
    return {k: v for k, v in pin.items() if k not in ("version", "digest")}


def check_public(pin):
    version = pin["version"]
    if version != LEGACY and version != "care-" + pin["digest"]:
        raise ValueError("Incorrect homepage version")
    raw = public_file(version, "manifest.json")
    if hashlib.sha256(raw).hexdigest() != pin["digest"]:
        raise ValueError("Homepage release manifest mismatch")
    body = json.loads(raw)
    if version == LEGACY:
        if (pin["digest"] != LEGACY_DIGEST or pin["wa"] != "wa-2026.12.16.2"
                or pin["bundle"] != "7a76eb3e1b14a81be2586305d2f21ef875715398b6f675632d3492bf30c5db65"):
            raise ValueError("Unexpected original pricing source")
        entries = media = body
    else:
        if body["source"] != metadata(pin):
            raise ValueError("Homepage pricing source mismatch")
        entries = body["files"]
        original = public_file(LEGACY, "manifest.json")
        if hashlib.sha256(original).hexdigest() != LEGACY_DIGEST:
            raise ValueError("Tutorial manifest mismatch")
        media = json.loads(original)
    for name in SAMPLES:
        if fingerprint(public_file(version, name)) != entries[name]:
            raise ValueError(f"Public content mismatch for {name}")
    for name in MEDIA:
        if fingerprint(public_file(LEGACY, name)) != media[name]:
            raise ValueError(f"Public content mismatch for {name}")
    print(f"Verified {len(entries)}-file homepage manifest, sample data and both tutorials")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upload", action="store_true")
    mode.add_argument("--published", action="store_true")
    mode.add_argument("--check-pins", action="store_true")
    args = parser.parse_args()
    pin = active()
    check_pins(pin)
    if args.published:
        check_public(pin)
    elif not args.check_pins:
        legacy = pin["version"] == LEGACY
        files = inventory(Path("build/care-scoped/US"), legacy)
        entries, raw = manifest(files, None if legacy else metadata(pin))
        if hashlib.sha256(raw).hexdigest() != pin["digest"]:
            raise ValueError("Unexpected homepage inventory SHA-256")
        print(f"Verified {len(entries)} files")
        if args.upload:
            upload(files, entries, raw, pin["version"])

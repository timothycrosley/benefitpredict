"""Build and check a local Pages/R2 split without changing the published tree."""

import argparse
import hashlib
import json
import re
import shutil
import urllib.request
from pathlib import Path

if __package__:
    from . import check_pages
else:
    import check_pages

SITE = check_pages.SITE
BUILD = SITE.parent / "build/us-static"
REMOTE = re.compile(r"us/(?!data/states\.json$)(basemaps|places|rx|data|prices)/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.json")
BODY = b'<body data-source="catalog">'


def files(root):
    if not root.is_dir() or root.is_symlink():
        raise ValueError(f"Expected directory: {root}")
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected link: {path}")
        if path.is_file():
            yield path.relative_to(root).as_posix()


def manifest(site):
    entries = {}
    for name in files(site):
        if REMOTE.fullmatch(name):
            data = (site / name).read_bytes()
            entries[name] = [len(data), hashlib.sha256(data).hexdigest()]
    if {name.split("/")[1] for name in entries} != {"places", "basemaps", "rx", "data", "prices"}:
        raise ValueError("Incomplete national data")
    raw = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    return "us-static-" + hashlib.sha256(raw).hexdigest(), raw


def pinned(name):
    return name in ("us/index.html", "index.html") or bool(re.fullmatch(r"wa/[a-z-]+/index.html", name))


def template(site, version, name="us/index.html"):
    page = (site / name).read_bytes()
    if name.startswith("wa/"):
        if b'<body id="home"' not in page:
            return page
        return page.replace(b'<body id="home"', f'<body id="home" data-us-release="{version}"'.encode(), 1)
    body = BODY if name == "us/index.html" else b"<body>"
    if page.count(body) != 1:
        raise ValueError("Cannot pin the national calculator release")
    return page.replace(body, body[:-1] + f' data-us-release="{version}">'.encode())


def stage(site, output, version, raw):
    # Never reuse an older directory, even after an interrupted build.
    output.mkdir(parents=True, exist_ok=False)
    release = output / "r2/releases" / version
    for name in files(site):
        target = (release if REMOTE.fullmatch(name) else output / "pages") / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if pinned(name):
            target.write_bytes(template(site, version, name))
        else:
            shutil.copyfile(site / name, target)
    (release / "manifest.json").write_bytes(raw)


def verify(site, output, version, raw):
    pages = output / "pages"
    release = output / "r2/releases" / version
    entries = json.loads(raw)
    if set(files(pages)) != set(files(site)) - entries.keys():
        raise ValueError("Unexpected Pages inventory")
    if set(files(output / "r2")) != {
        f"releases/{version}/{name}" for name in [*entries, "manifest.json"]
    }:
        raise ValueError("Unexpected R2 inventory")
    if (release / "manifest.json").read_bytes() != raw or manifest(release) != (version, raw):
        raise ValueError("R2 manifest or object mismatch")
    total = 0
    for name in files(pages):
        expected = template(site, version, name) if pinned(name) else (site / name).read_bytes()
        if (pages / name).read_bytes() != expected:
            raise ValueError(f"Pages content mismatch: {name}")
        total += len(expected)
    if total > check_pages.MAX_BYTES:
        raise ValueError("Pages budget exceeded")
    print(f"{version}\nPages: {total:,} bytes")
    print(f"R2: {len(entries):,} objects, {sum(item[0] for item in entries.values()):,} bytes plus manifest")


def check_public(version, raw):
    # The publisher writes this completion marker only after reading back every object.
    url = f"https://data.benefitpredict.org/releases/{version}/manifest.json"
    origin = "https://benefitpredict.org"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Origin": origin})
    with urllib.request.urlopen(request, timeout=60) as response:
        if (response.url != url or response.headers.get_content_type() != "application/json"
                or response.headers.get("Access-Control-Allow-Origin") not in (origin, "*")
                or "immutable" not in response.headers.get("Cache-Control", "")
                or response.read(len(raw) + 1) != raw):
            raise ValueError("Published national manifest mismatch")
    print("Verified public release manifest")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pack", "verify"])
    parser.add_argument("name", help="Fresh candidate name under build/us-static/")
    parser.add_argument("--published", action="store_true", help="Require the public R2 completion marker")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.name):
        parser.error("Invalid candidate name")
    check_pages.check(SITE)
    version, raw = manifest(SITE)
    output = BUILD / args.name
    if args.action == "pack":
        stage(SITE, output, version, raw)
    verify(SITE, output, version, raw)
    if args.published:
        check_public(version, raw)

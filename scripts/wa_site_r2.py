"""Stage, upload, and hydrate the versioned Washington static data release on Cloudflare R2.

Commands:
  python3 scripts/wa_site_r2.py pack                  # Stage site/wa .json/.pmtiles into build/wa-site-r2/WA
  python3 scripts/wa_site_r2.py remove-bundled        # Remove staged .json/.pmtiles from site/wa (keeps data-release.json)
  python3 scripts/wa_site_r2.py upload [--upload]     # Dry-run or upload staged tree to R2 (requires owner approval)
  python3 scripts/wa_site_r2.py hydrate               # Download/verify release from R2 into build/wa-site-r2/WA for tests/CI
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE_WA = ROOT / "site/wa"
MANIFEST_IN_GIT = SITE_WA / "data-release.json"
STAGE_DIR = ROOT / "build/wa-site-r2/WA"
DEFAULT_VERSION = "wa-site-2026.12.18.1"
R2_ORIGIN = "https://data.benefitpredict.org"
DATA_SUFFIXES = {".json", ".pmtiles"}
CONTENT_TYPES = {
    ".json": "application/json; charset=utf-8",
    ".pmtiles": "application/octet-stream",
}


def wa_data_root() -> Path:
    """Return site/wa when bundled locally, otherwise the hydrated R2 stage directory."""
    return SITE_WA if (SITE_WA / "king/data/plans.json").exists() else STAGE_DIR


def _sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _data_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.is_file()
        and p.suffix in DATA_SUFFIXES
        and p.relative_to(root).as_posix() not in ("data-release.json", "manifest.json")
    )


def pack(version: str = DEFAULT_VERSION) -> dict:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", version):
        raise ValueError(f"Invalid version {version!r}")
    src_files = _data_files(SITE_WA)
    if not src_files:
        src_files = _data_files(STAGE_DIR)
        src_root = STAGE_DIR
    else:
        src_root = SITE_WA
    if not src_files:
        raise RuntimeError("No WA data files found in site/wa or build/wa-site-r2/WA")

    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    tree_digest = hashlib.sha256()
    total_bytes = 0

    for src in src_files:
        rel = src.relative_to(src_root).as_posix()
        dst = STAGE_DIR / rel
        if src.resolve() != dst.resolve():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        size = dst.stat().st_size
        digest = _sha256(dst)
        total_bytes += size
        tree_digest.update(rel.encode() + b"\0" + bytes.fromhex(digest))
        entries.append({"path": rel, "bytes": size, "sha256": digest})

    base = f"{R2_ORIGIN}/releases/{version}/WA/"
    manifest = {
        "version": version,
        "base": base,
        "files": len(entries),
        "bytes": total_bytes,
        "sha256": tree_digest.hexdigest(),
        "entries": entries,
    }
    (STAGE_DIR / "manifest.json").write_text(json.dumps(manifest, separators=(",", ":")) + "\n")

    release_ptr = {k: manifest[k] for k in ("version", "base", "files", "bytes", "sha256")}
    MANIFEST_IN_GIT.write_text(json.dumps(release_ptr, indent=2) + "\n")
    _sync_data_base_js(version, base)
    _refresh_version_hashes()
    print(f"Staged {len(entries)} files ({total_bytes:,} bytes) in {STAGE_DIR}")
    print(f"Wrote {MANIFEST_IN_GIT} (version={version}, sha256={release_ptr['sha256'][:16]}...)")
    return release_ptr


def _sync_data_base_js(version: str, base: str) -> None:
    path = SITE_WA / "data-base.js"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    updated = re.sub(r'version:\s*"[^"]+"', f'version: "{version}"', text, count=1)
    updated = re.sub(r'base:\s*"[^"]+"', f'base: "{base}"', updated, count=1)
    if updated != text:
        path.write_text(updated, encoding="utf-8")


def _refresh_version_hashes() -> None:
    """Propagate versioned dependency changes to every calculator entry point."""
    site = SITE_WA.parent
    workplace = site / "us/workplace"
    assets = sorted([
        *SITE_WA.rglob("*"), *(site / "app").glob("*.js"),
        site / "index.html", *site.glob("*.js"),
        workplace / "index.html", *workplace.glob("*.js"),
        site / "us/index.html", *(site / "us").glob("*.js"), *(site / "us").glob("*.mjs"),
    ])
    for _ in range(16):
        changed = False
        for path in assets:
            if path.suffix not in {".html", ".js", ".mjs"} or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")

            def repl(match: re.Match[str]) -> str:
                quote, rel = match.group(1), match.group(2)
                target = (path.parent / rel).resolve()
                if not target.is_file():
                    return match.group(0)
                return f"{quote}{rel}?v={_sha256(target)[:10]}"

            updated = re.sub(r"""(["'])(\.{1,2}/[^"'?]+\.(?:m?js|css))\?v=[a-zA-Z0-9]+""", repl, text)
            if updated != text:
                path.write_text(updated, encoding="utf-8")
                changed = True
        if not changed:
            return
    raise RuntimeError("Versioned calculator asset references did not converge")


def remove_bundled() -> None:
    manifest_path = STAGE_DIR / "manifest.json"
    if not manifest_path.exists():
        raise RuntimeError("Run `pack` first before removing bundled files from site/wa")
    manifest = json.loads(manifest_path.read_text())
    removed = 0
    for entry in manifest["entries"]:
        rel = entry["path"]
        staged = STAGE_DIR / rel
        if not staged.exists() or _sha256(staged) != entry["sha256"]:
            raise RuntimeError(f"Staged copy missing or mismatched for {rel}")
        bundled = SITE_WA / rel
        if bundled.exists():
            bundled.unlink()
            removed += 1
    # Clean up empty data/ and map/ directories under site/wa
    for d in sorted(SITE_WA.rglob("*"), reverse=True):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    print(f"Removed {removed} bundled WA data files from {SITE_WA}")


def upload(do_upload: bool = False) -> None:
    if __package__:
        from .r2_publish import BUCKET, client
    else:
        import sys
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from scripts.r2_publish import BUCKET, client

    manifest = json.loads((STAGE_DIR / "manifest.json").read_text())
    version = manifest["version"]
    files = sorted(p for p in STAGE_DIR.rglob("*") if p.is_file())
    plan = []
    for path in files:
        rel = path.relative_to(STAGE_DIR).as_posix()
        ctype = CONTENT_TYPES.get(path.suffix)
        if not ctype:
            raise ValueError(f"Unexpected file type in stage: {rel}")
        if path.suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
        plan.append((f"releases/{version}/WA/{rel}", path, ctype))

    total = sum(p.stat().st_size for _, p, _ in plan)
    print(("Uploading" if do_upload else "Dry run"), len(plan), f"objects ({total:,} bytes) to {manifest['base']}")
    if not do_upload:
        return

    s3 = client()

    def put(item):
        key, path, ctype = item
        s3.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=path.read_bytes(),
            IfNoneMatch="*",
            ContentType=ctype,
            CacheControl="public, max-age=31536000, immutable",
        )

    with ThreadPoolExecutor(16) as pool:
        list(pool.map(put, plan))
    print(f"Uploaded {len(plan)} objects to {manifest['base']}")


def _verify_manifest(manifest: dict, ptr: dict) -> list[dict]:
    """Recalculate manifest count, total bytes, and tree SHA-256 against the Git pointer."""
    if manifest.get("version") != ptr["version"] or manifest.get("sha256") != ptr["sha256"]:
        raise RuntimeError("R2 manifest version or digest does not match site/wa/data-release.json")
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("R2 manifest has no entries")
    seen: set[str] = set()
    total_bytes = 0
    tree_digest = hashlib.sha256()
    for entry in entries:
        rel = entry.get("path")
        size = entry.get("bytes")
        digest = entry.get("sha256")
        if (
            not isinstance(rel, str)
            or not rel
            or rel.startswith("/")
            or ".." in Path(rel).parts
            or rel in seen
        ):
            raise RuntimeError(f"Invalid or duplicate manifest path: {rel!r}")
        if not isinstance(size, int) or size < 0:
            raise RuntimeError(f"Invalid byte size for {rel}: {size!r}")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise RuntimeError(f"Invalid SHA-256 for {rel}: {digest!r}")
        seen.add(rel)
        total_bytes += size
        tree_digest.update(rel.encode() + b"\0" + bytes.fromhex(digest))
    if len(entries) != ptr["files"] or total_bytes != ptr["bytes"]:
        raise RuntimeError(
            f"R2 manifest totals ({len(entries)} files, {total_bytes} bytes) "
            f"do not match pointer ({ptr['files']} files, {ptr['bytes']} bytes)"
        )
    if tree_digest.hexdigest() != ptr["sha256"]:
        raise RuntimeError("Recomputed R2 manifest SHA-256 does not match site/wa/data-release.json")
    return entries


def hydrate() -> None:
    ptr = json.loads(MANIFEST_IN_GIT.read_text())
    base = ptr["base"]
    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = STAGE_DIR / "manifest.json"
    if not manifest_path.exists():
        req = urllib.request.Request(base + "manifest.json", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            manifest_path.write_bytes(r.read())
    manifest = json.loads(manifest_path.read_text())
    entries = _verify_manifest(manifest, ptr)

    stage_root = STAGE_DIR.resolve()
    missing = []
    for entry in entries:
        dst = (STAGE_DIR / entry["path"]).resolve()
        if stage_root not in dst.parents:
            raise RuntimeError(f"Manifest path escapes stage directory: {entry['path']}")
        if not dst.exists() or dst.stat().st_size != entry["bytes"] or _sha256(dst) != entry["sha256"]:
            missing.append(entry)

    if not missing:
        print(f"Verified {len(entries)} cached WA data files in {STAGE_DIR}")
        return

    def fetch_one(entry):
        dst = (STAGE_DIR / entry["path"]).resolve()
        if stage_root not in dst.parents:
            raise RuntimeError(f"Manifest path escapes stage directory: {entry['path']}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(base + entry["path"], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
        if len(body) != entry["bytes"] or hashlib.sha256(body).hexdigest() != entry["sha256"]:
            raise RuntimeError(f"Integrity mismatch for {entry['path']}")
        dst.write_bytes(body)

    print(f"Hydrating {len(missing)}/{len(entries)} WA data files from {base} ...")
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(fetch_one, missing))
    print(f"Hydrated {len(missing)} files into {STAGE_DIR}")


def serve(port: int = 8123, codes: Path | None = None, national: str | None = None, candidate: Path | None = None) -> None:
    """Serve site/ locally and map /releases/<version>/WA/ -> build/wa-site-r2/WA/."""
    import functools
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    ptr = json.loads(MANIFEST_IN_GIT.read_text())
    prefix = f"/releases/{ptr['version']}/WA/"
    cash_prefix = "/releases/wa-cash-2026.12.21.2/WA/cash/"
    cash_dir = ROOT / "build/wa-cash/r2/WA/cash"

    # Optional public mirrors for offline browser tests. Expose only the
    # published relative paths, never arbitrary siblings of a staging folder.
    care = json.loads((Path(__file__).with_name("care_release.json")).read_bytes())
    workplace = "/releases/workplace-4f3c12019132a21256d3d2c284ddc186fba222482cba935d50b5a461543f3fcd/US/"
    pool = json.loads(Path(__file__).with_name("workplace_release.json").read_bytes())
    home = f"/releases/workplace-home-{pool['digest']}/US/"
    extras = {
        home: (
            ROOT / "build/rc/price-pool/public",
            r"(?:index|[A-Z]{2}|county/\d{5}|rates/(?:all|[A-Z0-9]{5}|MS-DRG-\d{3}))\.json\.gz",
        ),
        workplace: (
            ROOT / "build/rc/static-workplace/r2/us/workplace/data",
            r"(?:expanded/(?:uhc|bcbs|aetna|cigna)/)?(?:index|[A-Z]{2}/(?:index|part-\d+|providers|\d{5}))\.json\.gz",
        ),
        f"/releases/{care['version']}/US/": (
            ROOT / "build/care-scoped/US", r"(all|[A-Z0-9-]+|[0-9]{5}/all)\.json"
        ),
        "/releases/medicare-2027.1/US/": (ROOT / "build/medicare-2027.1/US", r"(fees|care)\.json"),
    }
    bundle = ROOT / "build/broad-bundle/index.json"
    if bundle.is_file():
        extras["/releases/marketplace-2026.12.20.1/"] = (
            ROOT / "build/marketplace-2026.12.20.1", r"index\.json|[A-Z]{2}/catalog\.json\.gz"
        )
        extras[f"/releases/marketplace-bundle-2026.12.20.{care['bundle'][:16]}/"] = (
            bundle.parent, r"index\.json"
        )
        for state, entry in json.loads(bundle.read_bytes())["states"].items():
            if re.fullmatch("[A-Z]{2}", state):
                extras["/" + entry["prices"].removesuffix("index.json")] = (
                    ROOT / "build/broad-public" / state, r"index\.json|(?:plans|providers|part-[0-9]+)\.json\.gz"
                )
    allowed_candidate = {}
    if candidate:
        # Only serve allowlisted public release objects, never the library or audit tree.
        base = candidate.resolve()
        for item,key in (("baseline.json","files"), ("candidate.json","added_files")):
            for name in json.loads((base/item).read_bytes())[key]:
                if not re.fullmatch(r"r2/releases/(?:marketplace[-.a-z0-9]+|additions-[0-9a-f]{64})/(?:[A-Z]{2}/)?(?:index|catalog|plans|providers|part-[0-9]+)\.json(?:\.gz)?|r2/releases/additions-[0-9a-f]{64}/(?:catalog|prices|supplement)/[A-Z]{2}/[0-9]{5}\.json\.gz", name):
                    if name.startswith("library/"):
                        continue
                    raise ValueError(name)
                public = (base/name).resolve()
                if public != base/name:
                    raise ValueError(name)
                allowed_candidate["/" + name.removeprefix("r2/")] = public
    pages = ROOT / "site"
    if national:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", national):
            raise ValueError("Invalid national build name")
        root = ROOT / "build/us-static" / national
        pages = root / "pages"
        version, = (root / "r2/releases").iterdir()
        if not re.fullmatch(r"us-static-[0-9a-f]{64}", version.name):
            raise ValueError("Invalid static release")
        extras[f"/releases/{version.name}/us/"] = (
            version / "us", r"(?:basemaps|places|rx|prices|data)/(?:[\w-]+/)*[\w-]+\.json"
        )
    if codes:
        extras[f"/releases/{care['wa']}/WA/"] = (
            codes, r"(index|[a-z-]+/(plans|part-[a-p]))\.json\.gz"
        )

    class Handler(SimpleHTTPRequestHandler):
        def tutorial(self):
            # Only the two demo exports, never the capture directory or setup data.
            path = self.path.split("?", 1)[0]
            if not re.fullmatch(r"/tutorials/(iPhone-only|Computer-to-iPhone)\.(mp4|webm|vtt)", path):
                return False
            target = ROOT / "build/iphone" / path.rsplit("/", 1)[1]
            if not target.is_file() or target.is_symlink():
                self.send_error(404)
                return True
            size = target.stat().st_size
            start, end = 0, size - 1
            # Safari probes the first bytes before starting playback.
            part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            if part:
                start = int(part[1])
                end = min(end, int(part[2] or end))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return True
            self.send_response(206 if part else 200)
            if part:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            if self.command == "GET":
                with target.open("rb") as stream:
                    stream.seek(start)
                    self.wfile.write(stream.read(end - start + 1))
            return True

        def do_HEAD(self):
            if not self.tutorial():
                super().do_HEAD()

        def do_GET(self):
            if self.tutorial():
                return
            path_only = self.path.split("?", 1)[0]
            if path_only in allowed_candidate:
                body = allowed_candidate[path_only].read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip" if path_only.endswith(".gz") else "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            for base, (directory, allowed) in extras.items():
                if path_only.startswith(base):
                    rel = path_only[len(base):]
                    target = (directory / rel).resolve()
                    if not (re.fullmatch(allowed, rel) and target.is_relative_to(directory.resolve())
                            and target.is_file()):
                        self.send_error(404)
                        return
                    body = target.read_bytes()
                    self.send_response(200)
                    if base in (workplace, home):
                        self.send_header("Content-Encoding", "gzip")
                        self.send_header("Content-Type", "application/json")
                    else:
                        self.send_header("Content-Type", "application/gzip" if rel.endswith(".gz") else "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
            if path_only.startswith(prefix):
                rel = path_only[len(prefix):]
                target = (STAGE_DIR / rel).resolve()
                if str(target).startswith(str(STAGE_DIR.resolve())) and target.is_file():
                    body = target.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", CONTENT_TYPES.get(target.suffix, "application/octet-stream"))
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_error(404)
                return
            if path_only.startswith(cash_prefix):
                target = (cash_dir / path_only[len(cash_prefix):]).resolve()
                if str(target).startswith(str(cash_dir.resolve())) and target.is_file():
                    body = target.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/gzip")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_error(404)
                return
            return super().do_GET()

    print(f"Serving http://127.0.0.1:{port}/ (with local {prefix})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(pages))).serve_forever()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_pack = sub.add_parser("pack")
    p_pack.add_argument("--version", default=DEFAULT_VERSION)
    sub.add_parser("remove-bundled")
    p_up = sub.add_parser("upload")
    p_up.add_argument("--upload", action="store_true")
    sub.add_parser("hydrate")
    sub.add_parser("refresh-assets", help="Refresh browser asset hashes without staging data")
    p_srv = sub.add_parser("serve")
    p_srv.add_argument("--port", type=int, default=8123)
    p_srv.add_argument("--national", help="Serve a verified build/us-static candidate")
    p_srv.add_argument("--codes", type=Path, help="Local WA code website directory for the active release")
    p_srv.add_argument("--candidate", type=Path, help="Local additive release directory")
    args = ap.parse_args()
    if args.cmd == "pack":
        pack(args.version)
    elif args.cmd == "remove-bundled":
        remove_bundled()
    elif args.cmd == "upload":
        upload(do_upload=args.upload)
    elif args.cmd == "hydrate":
        hydrate()
    elif args.cmd == "refresh-assets":
        _refresh_version_hashes()
    elif args.cmd == "serve":
        serve(args.port, args.codes, args.national, args.candidate)


if __name__ == "__main__":
    main()

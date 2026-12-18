"""Check the launch snapshot and final publish directory without modifying either."""

import hashlib
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
# Project budget based on the last successful deployment, not a promise from Pages.
MAX_BYTES = 1_068_000_000
SNAPSHOT = "a004586ec6ac7c716cda9c50bea9980b66a136cdc78b501f8a0115efe49262c7"


def inventory(root):
    total = 0
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected link in site: {path}")
        if not path.is_file():
            continue
        total += path.stat().st_size
        name = path.relative_to(root).as_posix()
        # The source index is rebuilt from documentation on every deployment.
        if path.suffix in {".json", ".pmtiles"} and name != "sources/directory.json":
            digest.update(name.encode() + b"\0")
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
    return total, digest.hexdigest()


def check(root):
    total, digest = inventory(root)
    print(f"Pages files: {total:,} bytes (budget {MAX_BYTES:,})")
    if digest != SNAPSHOT:
        raise SystemExit("Published data is frozen. See docs/hosting.md.")
    if total > MAX_BYTES:
        raise SystemExit("Pages budget exceeded. See docs/hosting.md.")


if __name__ == "__main__":
    check(SITE)

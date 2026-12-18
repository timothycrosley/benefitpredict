"""Check the launch snapshot and final publish directory without modifying either."""

import hashlib
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
# Project budget based on the last successful deployment, not a promise from Pages.
MAX_BYTES = 1_068_000_000
SNAPSHOT = "151af045afe361f071b0311fc3369494507c759c4a3ced1fb2e622a487d873b9"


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

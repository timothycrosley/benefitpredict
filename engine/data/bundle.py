"""Reproducible Node distribution of the same reader served in the guides."""
import gzip
import io
from pathlib import Path
import sys
import tarfile

root = Path(__file__).resolve().parents[2]
target = root / "site/guides/benefitpredict-data.tgz"
sources = {name: root / "engine/data" / name for name in ("package.json", "cli.mjs", "index.d.mts")}
sources["LICENSE"] = root / "engine/LICENSE"
for name in ("app/releases.js", "guides/market.mjs", "guides/wa-pins.mjs"):
    sources[name] = root / "site" / name

buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w") as archive:
    for name, path in sources.items():
        entry = tarfile.TarInfo("package/" + name)
        entry.mode = 0o755 if name == "cli.mjs" else 0o644
        entry.size = path.stat().st_size
        with path.open("rb") as stream:
            archive.addfile(entry, stream)

data = gzip.compress(buf.getvalue(), mtime=0)
if "--check" in sys.argv:
    if gzip.decompress(target.read_bytes()) != buf.getvalue():
        raise SystemExit("Stale county reader. Run python3 engine/data/bundle.py")
else:
    target.write_bytes(data)

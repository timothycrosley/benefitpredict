"""Build the self-contained source download served by the Blood guide."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo
import sys

root = Path(__file__).resolve().parent
target = root.parents[1] / "site/blood/benefitpredict-blood.zip"
sources = {p.name: p.read_bytes() for p in sorted(root.glob("*.blood"))}
sources["LICENSE"] = (root.parent / "LICENSE").read_bytes()

if "--check" in sys.argv:
    with ZipFile(target) as archive:
        if archive.namelist() != list(sources) or any(
            archive.read(name) != data for name, data in sources.items()
        ):
            raise SystemExit("Stale Blood download. Run python3 engine/blood/bundle.py")
else:
    with ZipFile(target, "w") as archive:
        for name, data in sources.items():
            archive.writestr(ZipInfo(name), data)

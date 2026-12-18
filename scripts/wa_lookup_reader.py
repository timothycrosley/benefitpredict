"""Add the shared-file reader to a private copy of the existing launch wheel."""

import base64
import csv
import hashlib
import io
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.wa_lookup import D
from scripts.wa_storage import batch


def _stream_member(archive, name, path):
    info = ZipInfo(name)
    info.compress_type = ZIP_DEFLATED
    if hasattr(info, "compress_level"):
        info.compress_level = 3
    else:  # CPython 3.12
        info._compresslevel = 3
    info.file_size = expected = path.stat().st_size
    checksum = hashlib.sha256()
    size = 0
    with path.open("rb") as source, archive.open(info, "w") as target:
        while data := source.read(1024**2):
            checksum.update(data)
            size += target.write(data)
    if expected != size:
        raise ValueError("Changed wheel input length")
    return checksum.digest(), size


def wheel(output, package, version, deps, files, extras=None, *, python="3.12", max_bytes=99_999_999):
    """Small deterministic PEP 427 pure wheel writer with hashed RECORD."""
    if not re.fullmatch("[0-9]+(?:[.][0-9]+)+", version) or not re.fullmatch("[a-z_0-9]+", package):
        raise ValueError("Invalid wheel identity")
    filename = f"{package}-{version}-py3-none-any.whl"
    dist = f"{package}-{version}.dist-info/"
    headers = [
        "Metadata-Version: 2.3",
        "Name: " + package.replace("_", "-"),
        "Version: " + version,
        "Summary: BenefitPredict offline private evaluation build",
        "Classifier: Private :: Do Not Upload",
        f"Requires-Python: >={python}",
    ]
    headers.extend("Requires-Dist: " + dep for dep in deps)
    for key, reqs in sorted((extras or {}).items()):
        headers.append("Provides-Extra: " + key)
        headers.extend(f'Requires-Dist: {dep}; extra == "{key}"' for dep in reqs)
    files = {
        package + "/__init__.py": b"",
        **files,
        dist + "METADATA": ("\n".join(headers) + "\n\n").encode(),
        dist + "WHEEL": b"Wheel-Version: 1.0\nGenerator: BenefitPredict\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        dist + "licenses/LICENSE": Path("LICENSE"),
    }
    rows = io.StringIO()
    writer = csv.writer(rows, lineterminator="\n")
    with ZipFile(output / filename, "w") as z:
        for name, item in sorted(files.items()):
            if isinstance(item, Path):
                checksum, size = _stream_member(z, name, item)
            else:
                checksum, size = hashlib.sha256(item).digest(), len(item)
                z.writestr(ZipInfo(name), item, compress_type=ZIP_DEFLATED, compresslevel=3)
            key = base64.urlsafe_b64encode(checksum).rstrip(b"=").decode()
            writer.writerow([name, "sha256=" + key, size])
        writer.writerow([dist + "RECORD", "", ""])
        z.writestr(ZipInfo(dist + "RECORD"), rows.getvalue().encode())
    if max_bytes is not None and (output / filename).stat().st_size > max_bytes:
        raise ValueError("Oversized wheel " + filename)


if __name__ == "__main__":
    with batch(1_000_000_000):
        if D.resolve() != D or D.is_mount():
            raise ValueError("Invalid stage")
        folder = D / "reader"
        folder.mkdir(exist_ok=False)
        base = Path(
            "build/python-rates/nationwide/benefitpredict_rates-0.1.0-py3-none-any.whl"
        )
        with ZipFile(base) as z:
            files = {
                name: z.read(name)
                for name in z.namelist()
                if name.startswith("benefitpredict_rates/data/")
                and not name.endswith("/")
            }
        if not files:
            raise ValueError("Missing base wheel data")
        for name in ("__init__.py", "py.typed"):
            files["benefitpredict_rates/" + name] = (
                Path("python/benefitpredict_rates") / name
            ).read_bytes()
        wheel(folder, "benefitpredict_rates", "0.1.1", [], files, python="3.10")

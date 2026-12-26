"""Prove the shipped reader works without importing the editable checkout."""

import ast
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import duckdb

from python import build_library


def test_clean_reader_distribution(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    monkeypatch.setattr(build_library, "OUT", dist)
    build_library.main()
    (wheel,) = dist.glob("*.whl")
    (source,) = dist.glob("*.tar.gz")
    with zipfile.ZipFile(wheel) as z, tarfile.open(source) as tar:
        modules = {
            p.removeprefix("benefitpredict/")
            for p in z.namelist()
            if p.startswith("benefitpredict/") and not p.endswith("/")
        }
        assert modules == set(build_library.MODULES) | {"py.typed"}
        assert "_inpatient.py" in modules
        for name in build_library.MODULES:
            relative = f"benefitpredict/{name}"
            (path,) = [p for p in tar.getnames() if p.endswith(f"/src/{relative}")]
            original = (build_library.ROOT / "src" / relative).read_bytes()
            assert tar.extractfile(path).read() == z.read(relative) == original
            ast.parse(original, filename=relative, feature_version=(3, 10))
    dest = tmp_path / "installed"
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-index",
            "--no-cache",
            "--no-deps",
            "--python",
            sys.executable,
            "--target",
            str(dest),
            str(wheel),
        ],
        cwd=tmp_path,
        check=True,
    )
    # -I alone still runs editable-install .pth files. -S omits them.
    subprocess.run(
        [
            sys.executable,
            "-IBS",
            "-c",
            """
import sys
from pathlib import Path
import hashlib
from io import BytesIO
from importlib.metadata import version, requires
sys.path[:0]=sys.argv[1:]
if hasattr(hashlib,'file_digest'):
    del hashlib.file_digest
import benefitpredict as bp
from benefitpredict import _inpatient
from benefitpredict.dataset import _sha256
root=Path(sys.argv[1])/'benefitpredict'
assert Path(bp.__file__).resolve().parent==root.resolve()
assert Path(_inpatient.__file__).resolve().parent==root.resolve()
assert _inpatient.INPATIENT
assert bp.__version__ == version("benefitpredict") == "0.3.0"
assert any(r.partition(";")[0].strip() == "benefitpredict-native==0.2.0" for r in requires("benefitpredict"))
assert all(hasattr(bp, name) for name in bp.__all__)
assert bp.cached_states(cache_dir=Path.cwd()/'empty')==()
assert len(bp.STATES)==51
for buf in (b'',b'abc',b'abc'*500000):
    assert _sha256(BytesIO(buf))==hashlib.sha256(buf).hexdigest()
""",
            str(dest),
            str(Path(duckdb.__file__).resolve().parents[1]),
        ],
        cwd=tmp_path,
        check=True,
    )

"""Build only the public reader. The repository root project is the ingestion CLI."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "python-library"
MODULES = (
    "__init__.py",
    "_inpatient.py",
    "dataset.py",
    "downloads.py",
    "procedure_vocab.py",
    "pricing.py",
    "records.py",
    "washington.py",
)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        project = Path(work)
        package = project / "src" / "benefitpredict"
        package.mkdir(parents=True)
        for name in MODULES:
            shutil.copyfile(ROOT / "src" / "benefitpredict" / name, package / name)
        (package / "py.typed").touch()
        shutil.copyfile(ROOT / "LICENSE", project / "LICENSE")
        shutil.copyfile(ROOT / "python" / "library.md", project / "README.md")
        shutil.copyfile(ROOT / "python" / "library.toml", project / "pyproject.toml")
        subprocess.run(
            [
                "uv",
                "build",
                "--python",
                sys.executable,
                "--no-cache",
                "--offline",
                "--out-dir",
                str(OUT),
            ],
            cwd=project,
            check=True,
        )


if __name__ == "__main__":
    main()

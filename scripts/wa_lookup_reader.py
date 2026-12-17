"""Add the shared-file reader to a private copy of the existing launch wheel."""

from pathlib import Path
from zipfile import ZipFile

from scripts.goal3_storage import batch
from scripts.offline_wheels import wheel
from scripts.wa_lookup import D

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

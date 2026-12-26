"""Create a private replay destination from a complete inventory, leaving its parent intact."""

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from scripts.marketplace_discovery import DEST
from scripts.marketplace_resume import checkpoint
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def clone(source, destination):
    dbfile = source / "inventory.sqlite"
    with closing(sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True)) as reader:
        report, inputs = checkpoint(reader, source)
        target = destination / "inventory.sqlite"
        target.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(target)) as writer:
            reader.backup(writer, pages=4096)
            (destination / "progress.json").write_text(json.dumps(report, indent=2))
            require(
                checkpoint(writer, destination) == (report, inputs),
                "Concurrent refresh",
            )
            stamp, metrics = writer.execute(
                "select at,metrics from coverage_history order by at desc limit 1"
            ).fetchone()
            require(
                json.loads(metrics)["listings"]
                == writer.execute("select count(*) from current_basket").fetchone()[0],
                "Incomplete baseline",
            )
        (destination / "parent.json").write_text(
            json.dumps({"source": str(source), "generated_at": stamp}, indent=2)
        )


def fork():
    with reservation(
        2 * (DEST / "inventory.sqlite").stat().st_size + 1_000_000_000
    ) as root:
        directory = Path(
            tempfile.mkdtemp(
                prefix="review-", dir=data_directory(root / "staging/national-coverage")
            )
        )
        clone(DEST, directory)
        return directory


if __name__ == "__main__":
    print(fork().name)

"""Build each WA provider pack as soon as its pinned files are available."""

import subprocess
import sys
from time import sleep

from scripts.rc_providers import check
from scripts.rc_sources import BASE, REVS, sources

if __name__ == "__main__":
    check()
    todo = {
        p: list(sources(p)) for p in REVS if not (BASE / p / "report.json").exists()
    }
    failed = []
    while todo:
        for p, files in list(todo.items()):
            if any(not f.is_file() for f, *_ in files):
                continue
            check()
            print("Building", p, flush=True)
            with (BASE / p / "build.log").open("a") as log:
                status = subprocess.call(
                    [sys.executable, "-B", "-m", "scripts.rc_providers", p],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            if status:
                print("Failed", p, flush=True)
                failed.append(p)
            else:
                print((BASE / p / "report.json").read_text(), flush=True)
            del todo[p]
        if todo:
            sleep(45)
    if failed:
        sys.exit(f"Retry {failed}")

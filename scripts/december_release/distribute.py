"""One-time watcher for this specific national batch. No scheduled refresh."""

import re
import subprocess
import sys
import time
from pathlib import Path

from scripts.national_pipeline import groups
from scripts.national_release import CANDIDATES


def main():
    if "--upload" not in sys.argv:
        raise SystemExit("Publishing requires explicit approval and --upload")
    pid = Path("/proc") / str(int(sys.argv[1]))
    cmdline = (
        b".venv/bin/python\x00-B\x00-m\x00scripts.national_pipeline\x00--follow\x00"
    )

    def running():
        try:
            return (pid / "cmdline").read_bytes() == cmdline
        except FileNotFoundError:
            return False

    if not running():
        raise SystemExit("expected pipeline process is absent")
    states = dict(groups())
    done = {"FL", "TX", "CA", "GA", "WA"}
    pattern = re.compile(
        r"([A-Z]{2}) \((?:[1-9][0-9]*, ){3}[1-9][0-9]*\) "
        + re.escape(str(CANDIDATES))
        + r"/([a-f0-9]{16})/\1"
    )
    with open("build/national-pipeline20-v4.log") as log:
        complete = set()
        while True:
            live = running()
            pos = log.tell()
            entry = log.readline()
            if not entry.endswith("\n"):
                if not live:
                    break
                log.seek(pos)
                time.sleep(45)
                continue
            assembly = re.fullmatch(
                r"ASSEMBLE ([A-Z]{2}) ([0-9]+) ([0-9]+)", entry.strip()
            )
            if assembly:
                state, n, total = assembly.groups()
                complete.discard(state)
                if state in states and int(n) == int(total) == len(states[state]):
                    complete.add(state)
            match = pattern.fullmatch(entry.strip())
            if not match:
                continue
            state, version = match.groups()
            if state in done or state not in complete:
                continue
            done.add(state)
            path = CANDIDATES / version / state
            receipt = Path("build") / f"ship-{version}-{state}.log"
            if receipt.exists():
                print("Existing receipt, review", state, flush=True)
                continue
            print("Verifying", state, version, flush=True)
            with receipt.open("x") as out:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "scripts.national_publish",
                        str(path),
                        "--upload",
                    ],
                    check=False,
                    stdout=out,
                    stderr=subprocess.STDOUT,
                )
            print(
                "Review" if result.returncode else "Verified",
                state,
                version,
                flush=True,
            )
            if result.returncode == 0:
                subprocess.run(
                    [
                        ".venv/bin/python",
                        "-B",
                        "-m",
                        "scripts.december_release.release_map",
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
    print("Batch ended", sorted(states.keys() - done))


if __name__ == "__main__":
    main()

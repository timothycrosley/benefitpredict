"""One ingestion and one packaging worker with mutually reserved high-water estimates."""

import fcntl
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

ROOT = Path("/mnt/benefitpredict")
RESERVE = 400_000_000_000
CHECK = r"""
mountpoint -q /mnt/benefitpredict &&
findmnt -M /mnt/benefitpredict -o SOURCE,FSTYPE,LABEL,AVAIL &&
test "$(findmnt -nro UUID -M /mnt/benefitpredict)" = 5ed5b8e7-2c95-463e-9dcb-4becaad8528b &&
test "$(findmnt -nro FSTYPE -M /mnt/benefitpredict)" = ext4 &&
test "$(findmnt -nro LABEL -M /mnt/benefitpredict)" = benefitpredict &&
test "$(findmnt -nro SOURCE -M /mnt/benefitpredict)" = "$(readlink -e /dev/disk/by-id/nvme-Samsung_SSD_990_PRO_with_Heatsink_4TB_S7DSNJ0Y300983L)" &&
test -w /mnt/benefitpredict
"""


def remaining(free, *estimates):
    if not estimates or any(type(n) is not int or n < 0 for n in estimates):
        raise ValueError("Supply nonnegative byte estimates for all stages")
    available = free - RESERVE - sum(estimates)
    if available < 0:
        raise OSError(f"Defer batch, short by {-available} bytes")
    return available


@contextmanager
def directory_lock(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def reservation(*estimates, packaging=False):
    # Keep the full opposite allocation free, even when the other worker is idle.
    limit, other = (
        (250_000_000_000, 500_000_000_000)
        if packaging
        else (500_000_000_000, 250_000_000_000)
    )
    remaining(RESERVE + limit, *estimates)
    subprocess.run(["bash", "-ec", CHECK], check=True)
    with directory_lock(ROOT / "wheels" if packaging else ROOT) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run(["bash", "-ec", CHECK], check=True)
        remaining(shutil.disk_usage(ROOT).free, other, 10_000_000_000, *estimates)
        yield ROOT


def data_directory(path):
    """Require a real subdirectory of a verified project volume."""
    path = Path(path).absolute()
    if path.resolve() != path or ROOT not in path.parents or path == ROOT:
        raise RuntimeError(f"Unexpected destination {path}")
    for parent in (path, *path.parents):
        if parent == ROOT:
            break
        if parent.is_mount() or (parent.exists() and parent.stat().st_dev != ROOT.stat().st_dev):
            raise RuntimeError(f"Unexpected mount {parent}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


@contextmanager
def batch(*estimates, packaging=False):
    with reservation(*estimates, packaging=packaging):
        for sub in (
            "raw",
            "normalized",
            "staging",
            "cache",
            "reports",
            "wheels",
            "compact",
        ):
            directory = ROOT / sub
            if directory.resolve(strict=True) != directory or directory.is_mount():
                raise RuntimeError(f"Unexpected destination {directory}")
            path = directory / "goal3"
            if path.resolve() != path or path.is_mount():
                raise RuntimeError(f"Unexpected destination {path}")
            path.mkdir(mode=0o700, exist_ok=True)
        yield ROOT

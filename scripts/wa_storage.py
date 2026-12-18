"""Local storage root and workspace context for WA pipeline builds."""

from contextlib import contextmanager
from pathlib import Path

ROOT = Path("/mnt/benefitpredict")


@contextmanager
def batch(*estimates, packaging=False):
    yield

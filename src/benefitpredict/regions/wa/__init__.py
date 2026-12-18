"""Washington state data helpers."""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[4]


def wa_data_root(repo_root: Path | None = None) -> Path:
    """Return site/wa when bundled locally, otherwise the hydrated R2 stage directory."""
    root = repo_root or _REPO_ROOT
    bundled = root / "site/wa"
    return bundled if (bundled / "king/data/plans.json").exists() else root / "build/wa-site-r2/WA"

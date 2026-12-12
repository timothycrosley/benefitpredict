"""Local SQLite and file cache for MRF indexes and extracted negotiated rates."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from benefitpredict.models import NegotiatedRateRecord


def get_cache_dir() -> Path:
    """Return the benefitpredict cache directory (respects BENEFITPREDICT_CACHE_DIR)."""
    env_dir = os.environ.get("BENEFITPREDICT_CACHE_DIR")
    base = Path(env_dir) if env_dir else Path.home() / ".cache" / "benefitpredict"
    base.mkdir(parents=True, exist_ok=True)
    return base


class RateCache:
    """SQLite cache storing extracted MRF negotiated rates for instant repeat queries."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_cache_dir() / "rates.db")
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scan_log (
                    cache_key TEXT PRIMARY KEY,
                    carrier TEXT NOT NULL,
                    source_file TEXT NOT NULL,
                    scanned_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS negotiated_rates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cache_key TEXT NOT NULL,
                    billing_code TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rates_key_code ON negotiated_rates (cache_key, billing_code)"
            )

    def has_scan(self, cache_key: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM scan_log WHERE cache_key = ?", (cache_key,)
            ).fetchone()
            return row is not None

    def get_rates(self, cache_key: str) -> list[NegotiatedRateRecord]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM negotiated_rates WHERE cache_key = ?",
                (cache_key,),
            ).fetchall()
        return [NegotiatedRateRecord.model_validate_json(r[0]) for r in rows]

    def save_rates(
        self,
        cache_key: str,
        carrier: str,
        source_file: str,
        rates: list[NegotiatedRateRecord],
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM negotiated_rates WHERE cache_key = ?", (cache_key,))
            conn.execute("DELETE FROM scan_log WHERE cache_key = ?", (cache_key,))
            conn.execute(
                "INSERT INTO scan_log (cache_key, carrier, source_file) VALUES (?, ?, ?)",
                (cache_key, carrier, source_file),
            )
            conn.executemany(
                "INSERT INTO negotiated_rates (cache_key, billing_code, payload_json) VALUES (?, ?, ?)",
                [(cache_key, r.billing_code, r.model_dump_json()) for r in rates],
            )

    def clear(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM negotiated_rates")
            conn.execute("DELETE FROM scan_log")


def cache_index_json(name: str, data: dict) -> Path:
    """Save a downloaded MRF index JSON to disk."""
    path = get_cache_dir() / f"{name}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def load_cached_index_json(name: str) -> dict | None:
    """Load a cached MRF index JSON from disk if it exists."""
    path = get_cache_dir() / f"{name}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))

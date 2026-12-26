"""Exercise the setting diagnostic with synthetic receipts only."""

import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from scripts.marketplace_setting import diagnostic_groups, expiry_groups


class SettingExpiryTest(unittest.TestCase):
    def setUp(self):
        db = self.enterContext(
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "64MB",
                    "max_temp_directory_size": "0GB",
                }
            )
        )
        self.db = db
        self.rates = (
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "rates.parquet"
        )
        db.execute(
            """copy (select setting, 'professional' billing_class, 'ffs' negotiation_arrangement, expiration_date from (values
         ('outpatient','12/31/9999'), ('outpatient','9999-12-31'),
         ('outpatient','12/31/2026'), ('outpatient','01/01/2027'), ('outpatient','2026-12-30'),
         ('outpatient','02/29/2027'), ('outpatient',null), ('outpatient','1/2/2027'),
         ('outpatient','31/12/2027'), ('outpatient','2027-12-31T00:00:00'),
         ('both','12/31/9999')) as t(setting,expiration_date))
         to ? (format parquet)""",
            [str(self.rates)],
        )

    def test_mixed_dates_and_invalid_or_missing_values(self):
        rows = expiry_groups(self.db, self.rates)
        self.assertEqual(len(rows), 2)
        both, office = rows
        self.assertEqual(
            (office["n"], office["unknown_expiration"], office["sentinel_expiration"]),
            (10, 5, 2),
        )
        self.assertEqual(
            (office["earliest"], office["latest"]), ("2026-12-30", "2027-01-01")
        )
        self.assertEqual(
            (
                both["earliest"],
                both["latest"],
                both["unknown_expiration"],
                both["sentinel_expiration"],
            ),
            (None, None, 0, 1),
        )
        json.dumps(rows)

    def test_legacy_diagnostic_is_read_only(self):
        old = {
            "groups": [{"n": 11, "unknown_expiration": 9}],
            "meta": {"rate_rows": 11},
        }
        path = self.rates.with_name("audit.json")
        original = json.dumps(old)
        path.write_text(original)
        groups = diagnostic_groups(self.db, self.rates, old)
        self.assertEqual(sum(g["sentinel_expiration"] for g in groups), 3)
        self.assertEqual(json.dumps(old), original)
        self.assertEqual(path.read_text(), original)
        fresh = {**old, "groups": groups}
        self.assertEqual(
            diagnostic_groups(self.db, Path("absent.parquet"), fresh), groups
        )

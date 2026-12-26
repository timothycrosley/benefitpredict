"""Preserve exchange-specific exceptions when comparing RMHP controls."""

import sqlite3
import unittest
from unittest.mock import patch

from scripts.marketplace_co_rmhp import apply, limits, office


class RMHPTest(unittest.TestCase):
    def test_designated(self):
        self.assertEqual(
            limits(
                "Designated Network: $1,750 Individual / $3,500 Family; Network: $2,750 Individual /$5,500 Family"
            ),
            [[175000, 350000], [275000, 550000]],
        )
        row = {"primary_copay": "10", "primary_coinsurance": "Not Applicable"}
        value = "Designated Network: $10 copay /visit, deductible does not apply Network: $25 copay /visit, deductible does not apply"
        office(value, row, "primary", True)
        with self.assertRaises(ValueError):
            office(value.replace("$10", "$25"), row, "primary", True)

    def test_first_three(self):
        row = {
            "primary_copay": "50 Copay after deductible",
            "primary_coinsurance": "Not Applicable",
        }
        office(
            "PCP Visits 1-3: No Charge, deductible does not apply PCP Visits 4+: $50 copay /visit",
            row,
            "primary",
            False,
        )
        with self.assertRaises(ValueError):
            office("$50 copay /visit", row, "primary", False)

    def test_scope(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""create table imported(name primary key,version);
            create table offering(state,plan,county,name);
            insert into offering values('CO','97879CO0350001','08029','Monument');""")
        with patch(
            "scripts.marketplace_co_rmhp.review",
            return_value={
                "97879CO0350001": {"counties": ["08029"], "network": "Monument"}
            },
        ):
            apply(db)
            apply(db)
            self.assertEqual(
                db.execute("select count(*) from co_rmhp_design").fetchone(), (1,)
            )
            db.execute("update offering set county='08001'")
            with self.assertRaises(ValueError):
                apply(db)

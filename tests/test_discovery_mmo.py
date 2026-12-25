import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from scripts.discovery_mmo import directory, membership, office_price


def record(pid, year, tier="PREFERRED"):
    return {
        "plan_id": pid,
        "years": [year],
        "plan_id_type": "HIOS-PLAN-ID",
        "network_tier": tier,
    }


class TestMedicalMutual(unittest.TestCase):
    def test_terms(self):
        p = {
            "billing_class": "professional",
            "setting": "outpatient",
            "service_code": ["11"],
            "negotiated_type": "negotiated",
            "negotiated_rate": Decimal("88.42"),
            "expiration_date": "2026-12-01",
        }
        self.assertEqual(office_price(p), 8842)
        for k, v in (
            ("billing_code_modifier", ["26"]),
            ("setting", "both"),
            ("billing_class", "institutional"),
            ("service_code", ["21"]),
            ("negotiated_rate", Decimal("1.725")),
            ("expiration_date", "2026-11-30"),
            ("negotiated_rate", 0),
            ("negotiated_type", "per diem"),
        ):
            self.assertIsNone(office_price({**p, k: v}))

    def test_years_tiers(self):
        self.assertEqual(
            membership(
                {
                    "plans": [
                        record("A", 2026),
                        record("B", 2026),
                        record("C", 2027, "OTHER"),
                        record("D", 2027),
                    ]
                },
                {"A": 2026, "B": 2027, "C": 2027},
            ),
            {"A"},
        )

    def test_same_record_required(self):
        row = {
            "npi": "1234567893",
            "type": "INDIVIDUAL",
            "last_updated_on": "2026-12-18",
            "addresses": [{"state": "OH", "zip": "43001"}],
        }
        a, b = record("A", 2026), record("B", 2027)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.json"
            p.write_text(json.dumps([{**row, "plans": [a]}, {**row, "plans": [b]}]))
            self.assertEqual(directory(p, {"B"}, {"A"})[1], {})
            p.write_text(json.dumps([{**row, "plans": [a, b]}]))
            loc, _, counts = directory(p, {"B"}, {"A"})
            self.assertEqual(counts["same_record_all"], 1)
            self.assertEqual(loc["1234567893"], {"39089"})

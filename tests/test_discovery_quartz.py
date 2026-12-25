"""Checks for ambiguous terms and hospital addresses."""

import unittest
from decimal import Decimal

from scripts.discovery_quartz import EXPIRY, SERVICE, addresses, products, term


class QuartzTest(unittest.TestCase):
    def test_precise_dated_terms(self):
        item = {"billing_code": "470", "negotiation_arrangement": "ffs"}
        price = {
            "negotiated_type": "negotiated",
            "negotiated_rate": Decimal("1000.03"),
            "setting": "inpatient",
            "billing_class": "institutional",
            "expiration_date": EXPIRY,
            "service_code": SERVICE,
        }
        self.assertEqual(term(item, price), 100003)
        self.assertIsNone(term(item, price | {"negotiated_type": "percentage"}))
        for key, value in [
            ("service_code", ["22"]),
            ("expiration_date", "2024-12-31"),
            ("billing_code_modifier", ["26"]),
            ("additional_information", "condition"),
            ("negotiated_rate", Decimal("2.0001")),
            ("negotiated_type", "per diem"),
        ]:
            with self.assertRaises(ValueError):
                term(item, price | {key: value})

    def test_require_one_complete_location(self):
        row = {
            "addresses": [
                {
                    "state": "WI",
                    "zip": "53705",
                    "city": "MADISON",
                    "address": "600 HIGHLAND AVE",
                },
                {
                    "state": "WI",
                    "zip": "53792",
                    "city": "MADISON",
                    "address": "1675 HIGHLAND AVE",
                },
            ]
        }
        self.assertTrue(addresses(row, "Madison", "600 Highland Avenue", "53705"))
        self.assertFalse(addresses(row, "Madison", "600 Highland Avenue", "53792"))
        self.assertFalse(
            addresses(row, "Madison", "600 Highland Avenue Suite 4", "53705")
        )

    def test_non_disclosed_source(self):
        wrong = {
            "version": "2.2.1",
            "reporting_entity_name": "Quartz Health Solutions, Inc.",
            "last_updated_on": "2026-12-01",
            "reporting_structure": [
                {"in_network_files": [{"location": "unrelated.zip"}]}
            ],
        }
        with self.assertRaises(ValueError):
            products(wrong)

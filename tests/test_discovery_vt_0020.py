import unittest
from decimal import Decimal

from scripts.discovery_vt_0020 import cents
from scripts.discovery_vt_sites import verify_prefixes


class ExchangeVTTest(unittest.TestCase):
    def test_terms(self):
        r = {"negotiation_arrangement": "ffs"}
        p = {
            "setting": "outpatient",
            "service_code": ["22"],
            "negotiated_type": "negotiated",
            "negotiated_rate": Decimal("23.51"),
            "billing_class": "institutional",
            "expiration_date": "9999-12-31",
        }
        self.assertEqual(cents(r, p), 2351)
        for field, value in [
            ("setting", "both"),
            ("negotiated_rate", Decimal(".99")),
            ("service_code", ["22", "11"]),
            ("additional_information", "exception"),
            ("billing_code_modifier", ["26"]),
            ("negotiated_type", "percentage"),
            ("billing_class", "professional"),
            ("expiration_date", "2026-12-31"),
        ]:
            with self.subTest(field=field):
                self.assertIsNone(cents(r, p | {field: value}))
        self.assertIsNone(cents(r | {"negotiation_arrangement": "capitation"}, p))
        self.assertIsNone(cents(r | {"bundled_codes": ["001"]}, p))

    def test_markets(self):
        text = "ZII  Qualified Health Plan, Individual (EPO)\nZIG  Qualified Health Plan, Small Group (EPO)"
        verify_prefixes(text)
        for invalid in [text.replace("Individual", "Small Group"), text + "\n" + text]:
            with self.assertRaises(ValueError):
                verify_prefixes(invalid)

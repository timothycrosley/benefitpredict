import unittest

from scripts.discovery_nepa import cents


class TestNEPA(unittest.TestCase):
    def test_expiry_modifiers_and_scope(self):
        entry = {"billing_code_type": "CPT", "negotiation_arrangement": "ffs"}
        p = {
            "billing_class": "professional",
            "negotiated_type": "derived",
            "expiration_date": "2027-01-01",
            "setting": "outpatient",
            "service_code": ["11"],
            "negotiated_rate": 12,
        }
        self.assertEqual(cents(entry, {"negotiated_prices": [p]}), 1200)
        for delta in (
            {"billing_code_modifier": ["25"]},
            {"expiration_date": "2028-01-01"},
            {"service_code": ["11", "22"]},
            {"billing_class": "institutional"},
        ):
            self.assertIsNone(cents(entry, {"negotiated_prices": [p | delta]}))
        self.assertIsNone(cents(entry, {"negotiated_prices": [p, p]}))

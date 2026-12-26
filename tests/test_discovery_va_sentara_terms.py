import unittest

from scripts.discovery_va_sentara_terms import office


class Office(unittest.TestCase):
    def test_keeps_only_explicit_unique_pos(self):
        row = {
            "billing_class": "professional",
            "modifiers": "",
            "service_codes": "11,20",
            "negotiated_type": "fee schedule",
            "billing_code_type": "CPT",
            "negotiated_rate": 45.5,
            "other": False,
        }
        self.assertTrue(office([row], 4550))
        self.assertFalse(office([row, row], 4550))
        self.assertFalse(office([row, {**row, "service_codes": ""}], 4550))
        self.assertFalse(office([{**row, "other": True}], 4550))
        self.assertFalse(office([{**row, "billing_class": "institutional"}], 4550))
        self.assertFalse(office([row], 4551))
        self.assertFalse(office([{**row, "negotiated_rate": 0}], 0))

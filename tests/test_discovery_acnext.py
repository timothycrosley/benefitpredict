"""Keep flat panels and ambiguous institutional terms out of the price evidence."""

import unittest

from scripts.discovery_acnext import eligible, flat_panels


class Terms(unittest.TestCase):
    def test_case_shape(self):
        item = {
            "billing_code_type": "MS-DRG",
            "negotiation_arrangement": "ffs",
            "billing_code_type_version": "2026",
            "billing_code": "001",
        }
        price = {
            "negotiated_type": "negotiated",
            "billing_class": "institutional",
            "setting": "inpatient",
            "expiration_date": "9999-12-31",
            "negotiated_rate": "4001.12",
        }
        self.assertTrue(eligible(item, price))
        for change in [
            {"billing_code": "000"},
            {"billing_code_type": "DRG"},
            {"negotiation_arrangement": "capitation"},
        ]:
            self.assertFalse(eligible(item | change, price))
        for change in [
            {"negotiated_rate": "1.005"},
            {"setting": "both"},
            {"billing_class": "professional"},
            {"negotiated_rate": "-3"},
            {"expiration_date": "2026-12-01"},
            {"additional_information": "conditional"},
        ]:
            self.assertFalse(eligible(item, price | change))

    def test_flat_by_file_group_site_only(self):
        first = {
            "sha256": "a",
            "group_id": "a1",
            "npi": "000",
            "cents": 240000,
            "code": "001",
        }
        second = first | {"code": "002"}
        self.assertEqual(flat_panels([first, second, second])[0]["codes"], 2)
        for change in [
            {"sha256": "b"},
            {"group_id": "b1"},
            {"npi": "001"},
            {"cents": 500000},
            {"code": "001"},
        ]:
            self.assertFalse(flat_panels([first, second | change]))

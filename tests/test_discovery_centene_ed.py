from unittest import TestCase

from scripts.discovery_centene_ed import verify


class Emergency(TestCase):
    def setUp(self):
        self.row = {
            "provider_group_id": 1,
            "billing_key": 1,
            "rate_group_id": 1,
            "tin_type": "ein",
            "business_name": "Test",
            "valid": True,
            "hit": True,
            "labels": ["Exchange MO"],
            "multiplicity": 1,
            "service_codes": "23",
            "billing_code_type": "CPT",
            "billing_class": "professional",
            "modifiers": "",
            "setting": "outpatient",
            "negotiated_type": "negotiated",
            "negotiation_arrangement": "ffs",
            "expiration_date": "12/31/9999",
            "negotiated_rate": 90.0,
        }

    def check(self, *rows):
        return verify(rows, "Exchange MO", "TEST")

    def test_unmodified(self):
        self.assertTrue(self.check(self.row))
        self.assertTrue(
            self.check(self.row, {**self.row, "billing_key": 2, "modifiers": "25"})
        )
        self.assertTrue(
            self.check(self.row, {**self.row, "billing_key": 2, "service_codes": "11"})
        )

    def test_conflicts(self):
        for changed in (
            {"billing_key": 2},
            {"provider_group_id": 3, "hit": False, "service_codes": "22,23"},
            {"rate_group_id": 3, "labels": ["Else"], "service_codes": ""},
        ):
            self.assertFalse(self.check(self.row, {**self.row, **changed}))

    def test_invalid(self):
        for changed in (
            {"multiplicity": 2},
            {"service_codes": "22,23"},
            {"hit": False},
            {"labels": ["Else"]},
            {"valid": False},
            {"billing_class": "institutional"},
            {"modifiers": "25"},
        ):
            self.assertFalse(self.check({**self.row, **changed}))

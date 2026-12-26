from unittest import TestCase

from scripts.discovery_centene_tn_scope import exact, flags


class Scope(TestCase):
    def setUp(self):
        self.site = {
            "state": "TN",
            "postal": "38401",
            "city": "Sample",
            "street": "100 Main St",
            "suite": "Ste 601",
        }

    def test_suite(self):
        self.assertTrue(
            exact(self.site, ["100 MAIN STREET STE 601", "", "Sample", "38401"])
        )
        for a in (
            ["100 MAIN ST STE 601", "Suite 601", "Sample", "38401"],
            ["100 MAIN ST STE 101", "", "Sample", "38401"],
            ["100 MAIN ST", "", "Sample", "38401"],
            ["100 MAIN ST", "Suite 601", "Sample", "38402"],
            ["102 MAIN ST", "Suite 601", "Sample", "38401"],
        ):
            self.assertFalse(exact(self.site, a))

    def test_role(self):
        r = {
            "organization_npi": "1",
            "organization": "Test LLC",
            "locations": [["100 Main St", "101", "Sample", "38401"]],
            "secondary": [["100 Main St", "Suite 601", "Sample", "38401"]],
            "status": "A",
            "taxonomy": ["261QR1300X"],
        }
        q = [{"records": [r, r, dict(r, status="D", organization_npi="2")]}]
        self.assertEqual(
            flags(self.site, "Other LLC", q), [("1", "secondary", False, True)]
        )
        self.assertEqual(
            flags(self.site, "TEST LLC", q), [("1", "secondary", True, True)]
        )

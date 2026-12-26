from unittest import TestCase

from scripts.discovery_centene_ga_ky_ed import match_hospital


class Geography(TestCase):
    def test_clinician_and_site(self):
        street = {
            "city": "Sample",
            "state": "KY",
            "street": "111 Main St",
            "postal": "40000",
        }
        target = {**street, "registry_county": None, "targets": {"panel": ["21019"]}}
        org = {**street, "county": "21019", "previous": None}
        self.assertTrue(match_hospital(target, org))
        self.assertFalse(match_hospital(target, {**org, "county": "21035"}))
        self.assertFalse(match_hospital(target, {**org, "previous": "21035"}))
        self.assertFalse(match_hospital({**target, "registry_county": "21035"}, org))
        self.assertFalse(match_hospital(target, {**org, "street": "115 Main St"}))

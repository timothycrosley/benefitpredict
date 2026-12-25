import unittest

from scripts.discovery_va_directory import inspect

LINK = {
    "plan_id": "example",
    "plan_id_type": "HIOS-PLAN-ID",
    "network_tier": "PREFERRED",
    "years": [2025, 2026],
}
ROW = {
    "npi": "placeholder",
    "type": "FACILITY",
    "last_updated_on": "2025-09-09",
    "plans": [LINK],
}


class DirectoryPrefix(unittest.TestCase):
    def test_historical_only(self):
        self.assertEqual(inspect([ROW], {"example"}), (1, 1))
        with self.assertRaisesRegex(ValueError, "Plan year"):
            inspect([ROW | {"plans": [LINK | {"years": [2027]}]}], {"example"})

    def test_duplicates_fail(self):
        with self.assertRaisesRegex(ValueError, "Facility scope"):
            inspect([ROW, ROW], {"example"})
        with self.assertRaisesRegex(ValueError, "Plan count"):
            inspect([ROW | {"plans": [LINK, LINK]}], {"example"})

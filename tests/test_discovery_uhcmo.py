import unittest

from scripts.discovery_uhcmo import status


class BillingEvidence(unittest.TestCase):
    def test_conflict(self):
        self.assertEqual(
            status({"CLINIC", "HOSPITAL"}, "HOSPITAL", 1, 1), "multiple labels"
        )
        self.assertEqual(status({"CLINIC"}, "HOSPITAL", 1, 1), "name differs")

    def test_singleton(self):
        self.assertEqual(status({"HOSPITAL"}, "HOSPITAL", 1, 1), "exact name only")
        for members, bills in [(1, 2), (2, 1)]:
            self.assertEqual(
                status({"HOSPITAL"}, "HOSPITAL", members, bills),
                "shared group or conflicting bills",
            )

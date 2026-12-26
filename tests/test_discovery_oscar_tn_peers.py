from unittest import TestCase

from scripts.discovery_oscar_tn_peers import complete


class Cohort(TestCase):
    def test_missing_or_duplicate(self):
        codes = ["99203", "99213"]
        rows = [{"npi": p, "code": c} for p in ("A", "B") for c in codes]
        self.assertTrue(complete(rows, 2, codes))
        self.assertFalse(complete(rows[:-1], 2, codes))
        self.assertFalse(complete([*rows[:-1], rows[0]], 2, codes))
        self.assertFalse(complete(rows + rows, 2, codes))

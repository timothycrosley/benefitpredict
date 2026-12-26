import unittest

from scripts.discovery_wellpoint_access import tally


class TestAccess(unittest.TestCase):
    def test_biller_conflict(self):
        n = "1000000001"
        a = {"tin": {"type": "npi", "value": n}, "npi": [int(n)]}
        b = {"tin": {"type": "ein", "value": n}, "npi": [int(n)]}
        groups = {1: [a], 2: [b], 3: [a]}
        self.assertEqual(tally(groups, [(1, 15), (3, 15)])["same_npi_candidate"], 1)
        self.assertEqual(
            tally(groups, [(1, 15), (2, 15)]), {"npis": 1, "competing_billers": 1}
        )
        self.assertEqual(
            tally(groups, [(1, 15), (3, 16)]), {"npis": 1, "competing_rates": 1}
        )

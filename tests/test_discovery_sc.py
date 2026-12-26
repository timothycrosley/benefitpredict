import unittest

from scripts.discovery_sc import classify


class TestSC(unittest.TestCase):
    def test_location_is_separate(self):
        self.assertEqual(
            classify(["York", "Example", "hioscar.com"], {"York": "45091"}),
            {"45091": ["Example"]},
        )
        with self.assertRaises(ValueError):
            classify(["Unknown", "Hospital"], {"York": "45091"})

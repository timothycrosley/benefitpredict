import unittest

from scripts.discovery_uhcks import eligible


class Kansas(unittest.TestCase):
    def test_name(self):
        self.assertTrue(eligible("HOSPITAL, LLC", ["HOSPITAL"], 1, 1))
        self.assertFalse(eligible("HOSPITAL", ["HOSPITAL", "CLINIC"], 1, 1))
        self.assertFalse(
            eligible(
                "RURAL HEALTH RESOURCES OF JACKSON CO INC",
                ["RURAL HEALTH RSCS-JACKSON CTY"],
                1,
                1,
            )
        )

    def test_shared(self):
        for count, members in ((2, 1), (1, 2)):
            self.assertFalse(eligible("HOSPITAL", ["HOSPITAL"], count, members))

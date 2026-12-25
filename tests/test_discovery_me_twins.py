import unittest

from scripts.discovery_me_twins import geography, triplet


class MaineTwins(unittest.TestCase):
    def test_match_by_id(self):
        a = "48396ME0710081-01 48396ME0710071-01 48396ME0710080-01"
        b = "48396ME0710071-00 48396ME0710080-00 48396ME0710081-00"
        self.assertEqual(set(triplet(a, "-01")), set(triplet(b, "-00")))
        self.assertNotEqual(triplet(a, "-01"), triplet(b, "-00"))
        with self.assertRaises(ValueError):
            triplet(a, "-00")
        with self.assertRaises(ValueError):
            triplet(a.replace("0081", "0071"), "-01")

    def test_dc_only(self):
        geography("Washington, D.C. 20201", ["Washington"])
        for word in ("Washington", "counties", "ZIP code", "MES003"):
            with self.assertRaises(ValueError):
                geography(word, ["Washington"])

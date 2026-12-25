"""Controls on Rhode Island chart-to-filing identity."""

import unittest

from scripts.discovery_rhode import PRINT, dollars, family, match


class RhodeTest(unittest.TestCase):
    def test_anchors(self):
        self.assertEqual(dollars(49183), PRINT[6][3])
        self.assertNotEqual(dollars(49110), PRINT[6][3])
        self.assertNotEqual(dollars(71761), PRINT[4][0])
        self.assertNotEqual(dollars(38110), PRINT[7][1])
        self.assertEqual(len({v for entries in PRINT.values() for v in entries}), 18)

    def test_sibling_products(self):
        self.assertNotEqual(
            family("BlueCHiP Direct Advance 2300/4600"),
            family("BlueCHiP Direct 2300/4600"),
        )

    def test_renewal_gate(self):
        p = {
            "name": "VantageBlue Direct Plan 1600/3200",
            "issuer": "Issuer",
            "type": "PPO",
            "metal": "Gold",
        }
        r = {
            "PLAN_NAME": "VantageBlue Direct 1500/3000 WAPD",
            "COMPANY": "Issuer",
            "PLAN_TYPE": "PPO",
            "METAL": "Gold",
            "cents": 62974,
        }
        self.assertTrue(match(r, p, (630, 805, 1709)))
        self.assertFalse(match(r, p, (630, 805, 1708)))
        for key, value in [
            ("PLAN_NAME", "BasicBlue Direct 1600/3200"),
            ("COMPANY", "Other"),
            ("PLAN_TYPE", "HMO"),
            ("METAL", "Silver"),
        ]:
            self.assertFalse(match({**r, key: value}, p, (630, 805, 1709)))

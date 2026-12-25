import unittest

from scripts.discovery_musc import cents


class FacilityScopeTest(unittest.TestCase):
    def setUp(self):
        r = [""] * 27
        r[1:3] = ["71046", "HCPCS"]
        r[7:9] = ["facility", "outpatient"]
        r[16] = "50.42"
        r[23:26] = ["fee schedule", "25", "75"]
        self.row = r

    def test_unmodified(self):
        self.assertEqual(cents(self.row), 5042)
        for idx, val in [
            (1, "181"),
            (2, "MS-DRG"),
            (3, "0450"),
            (7, "professional"),
            (8, "both"),
            (11, "00"),
            (11, "TC"),
            (16, "80"),
            (16, "50.001"),
            (17, "10"),
            (18, "algorithm"),
            (22, "0"),
            (23, "other"),
            (26, "condition"),
        ]:
            with self.subTest(idx=idx, val=val):
                r = self.row.copy()
                r[idx] = val
                self.assertIsNone(cents(r))

    def test_fragment(self):
        self.assertIsNone(cents(self.row[:-1]))
        self.assertIsNone(cents(self.row + [""]))

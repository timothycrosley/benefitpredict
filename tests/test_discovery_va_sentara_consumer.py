import unittest

from scripts.discovery_va_sentara_consumer import compare


class Sentara(unittest.TestCase):
    def test_common_base(self):
        self.assertEqual(
            compare(
                {"2": 10890, "7": 9590, "9": 10000}, {"2": 1089, "7": 959, "9": 1000}
            ),
            (3, None),
        )

    def test_rounded_ratio_is_insufficient(self):
        hits, exception = compare(
            {"2": 145675, "7": 128284, "9": 133769}, {"2": 1089, "7": 959, "9": 1000}
        )
        self.assertEqual(hits, 3)
        self.assertEqual(exception["gap_cents"], "25000/1044351")

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            compare({"9": 10000}, {"2": 1089, "9": 1000})

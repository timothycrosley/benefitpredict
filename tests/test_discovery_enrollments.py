import unittest

from scripts.discovery_enrollments import query, trace


class Enrollment(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(query("MO")[:2], ("STATE", 250))
        self.assertEqual(query("191300")[:2], ("CCN", 10))
        self.assertEqual(query("1013068808")[:2], ("NPI", 10))

    def test_distinct_roles(self):
        rows = [
            {"NPI": "1013068808", "CCN": "19Z300"},
            {"NPI": "1588614036", "CCN": "191300"},
        ]
        self.assertEqual(
            [
                (r["npi_agrees"], r["ccn_agrees"])
                for r in trace("1013068808", "191300", rows)
            ],
            [(True, False), (False, True)],
        )
        self.assertEqual(len(trace("1588614036", "191300", rows)), 1)

import unittest

from scripts.discovery_fhcp import locations, preferred


class TestFHCP(unittest.TestCase):
    def test_preferred_year_and_id_type(self):
        row = {
            "plan_id": "x",
            "plan_id_type": "HIOS-PLAN-ID",
            "network_tier": "PREFERRED",
            "years": [2026, 2027],
        }
        self.assertEqual(
            preferred(
                [
                    row,
                    row | {"plan_id": "y", "years": [2026]},
                    row | {"plan_id": "z", "network_tier": "OTHER"},
                ]
            ),
            {"x"},
        )

    def test_fl_location_and_date(self):
        r = {
            "npi": "1234567890",
            "last_updated_on": "2026-01-01",
            "accepting": "accepting",
            "type": "INDIVIDUAL",
            "addresses": [
                {
                    "state": "FL",
                    "address": "1 Example",
                    "city": "Example",
                    "zip": "12345-0000",
                },
                {"state": "NC"},
            ],
        }
        self.assertEqual(
            list(locations(r)), [("1234567890", "INDIVIDUAL", "EXAMPLE", "12345", True)]
        )
        self.assertEqual(list(locations(r | {"last_updated_on": "2025-12-24"})), [])

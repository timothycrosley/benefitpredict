"""Maine Bureau and CMS evidence controls."""

import unittest
from decimal import Decimal
from unittest.mock import Mock

from scripts.discovery_medoi import cents, county_map, rate_check, scope


class MaineFilingTests(unittest.TestCase):
    def test_rates_retain_source_precision_and_round_only_after_rating(self):
        self.assertEqual(cents("$1,002.13"), 100213)
        self.assertEqual(
            rate_check(Decimal("45678.49"), Decimal(1), Decimal(3)), 137035
        )
        self.assertEqual(rate_check(101, Decimal("1.5"), Decimal(1)), 152)

    def test_exchange_classification_does_not_establish_availability(self):
        grid = {"96667ME0310171"}
        self.assertEqual(scope("96667ME0310171", grid), "on-grid, counties unknown")
        self.assertEqual(scope("96667ME0310178", grid), "issuer grid conflict")
        self.assertEqual(scope("33653ME0010008", grid), "withdrawn")
        self.assertIn("preliminary", scope("48396ME0710071", grid))
        with self.assertRaises(ValueError):
            scope("11593ME0310171", grid)

    def test_county_map_rejects_duplicate_or_conflicting_areas(self):
        geo = {
            str(i): [letter + " County", "1", None]
            for i, letter in enumerate("ABCDEFGHIJKLMNOP")
        }
        path = Mock()
        row = "Rating Area 1</p></td><td><p>A</p>"
        text = "".join(
            row.replace(">A<", ">" + letter + "<") for letter in "ABCDEFGHIJKLMNOP"
        )
        path.read_text.return_value = text
        self.assertEqual(len(county_map(path, geo)), 16)
        path.read_text.return_value = text + row
        with self.assertRaises(ValueError):
            county_map(path, geo)
        path.read_text.return_value = text.replace("Area 1", "Area 2")
        with self.assertRaises(ValueError):
            county_map(path, geo)

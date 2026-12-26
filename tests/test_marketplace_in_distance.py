import unittest

from scripts.marketplace_in_distance import assemble, miles


class IndianaZipProxy(unittest.TestCase):
    def test_county_scoped_origins(self):
        centers = {
            "18057": {"46077": [40, -86], "46280": [40.1, -86]},
            "18097": {"46077": [40, -86], "46202": [39.8, -86]},
        }
        units = [
            ("18057", "plan", "92004", "46280"),
            ("18097", "plan", "99213", "46202"),
        ]
        counties, counts = assemble(units + units, centers)
        self.assertEqual(counts["shared_origins"], 1)
        self.assertEqual(counts["origin_units"], 4)
        self.assertEqual(counties["18057"]["origins"]["46077"], 6.9)
        self.assertEqual(counties["18097"]["origins"]["46077"], 13.8)
        self.assertIsNone(counties["18097"]["origins"]["46202"])
        self.assertEqual(counties["18057"]["plans"]["plan"], ["92004"])
        self.assertNotIn("46280", counties["18097"]["origins"])

    def test_ambiguous_or_missing_destination(self):
        points = {"18003": {"46704": [41, -85], "46804": [41.1, -85]}}
        with self.assertRaisesRegex(ValueError, "distinct service"):
            assemble([("18003", "p", "99213", z) for z in points["18003"]], points)
        with self.assertRaisesRegex(ValueError, "outside county"):
            assemble([("18003", "p", "99213", "46280")], points)
        with self.assertRaisesRegex(ValueError, "Malformed"):
            assemble(
                [("18003", "p", "99213", "46704")], {"18003": {"46704": [-85, 41]}}
            )

    def test_coordinates(self):
        self.assertEqual(miles([40, -86], [41, -86]), 69.1)
        self.assertEqual(miles([40, -86], [40, -87]), 52.9)

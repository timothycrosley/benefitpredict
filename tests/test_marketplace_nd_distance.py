import unittest

from scripts.marketplace_nd_distance import assemble, destinations


class NorthDakotaZIP(unittest.TestCase):
    def test_cass_county_multiple_destinations(self):
        pts = {
            "58012": [46.9417, -97.1683],
            "58078": [46.8672, -96.9422],
            "58102": [46.9272, -96.8348],
            "58103": [46.8563, -96.8225],
            "58104": [46.7932, -96.8384],
        }
        plan = "37160ND2410002"
        counties, counts = assemble(
            {("38017", plan, "98941"): set(pts), ("38017", plan, "11102"): {"58104"}},
            {"38017": pts},
        )
        data = counties["38017"]
        self.assertEqual(data["plans"][plan]["98941"], sorted(pts))
        self.assertEqual(data["plans"][plan]["11102"], ["58104"])
        self.assertEqual(
            data["origins"]["58078"],
            {"58012": 11.8, "58078": None, "58102": 6.5, "58103": 5.7, "58104": 7.1},
        )
        self.assertEqual(counts["origin_units"], 10)
        self.assertEqual(counts["origin_unit_destinations"], 30)

    def test_shared_zip(self):
        centers = {
            "38001": {"58001": [46, -98], "58002": [46.1, -98]},
            "38003": {"58001": [46, -98], "58003": [46.2, -98]},
        }
        units = {("38001", "p", "x"): {"58002"}, ("38003", "p", "x"): {"58003"}}
        counties, counts = assemble(units, centers)
        self.assertEqual(counts["shared_origins"], 1)
        self.assertEqual(counties["38001"]["origins"]["58001"], {"58002": 6.9})
        self.assertEqual(counties["38003"]["origins"]["58001"], {"58003": 13.8})
        units["38001", "p", "x"].add("58003")
        with self.assertRaisesRegex(ValueError, "Missing county"):
            assemble(units, centers)

    def test_identity_and_part(self):
        def row(n, b, z="58001", cents=100, part=1):
            return ("38001", "p", "x", z, n, b, "role", cents, part, "hash")

        first = row("a", "one")
        parts = [{"sha256": "hash"}]
        result = destinations([first, row("b", "two", cents=200)], parts)
        self.assertEqual(result[("38001", "p", "x")], {"58001"})
        for conflict in (
            row("a", "two", "58002"),
            row("b", "one", "58002"),
            row("a", "one", cents=101),
            row("a", "one", part=0),
        ):
            with self.assertRaises(ValueError):
                destinations([first, conflict], parts)

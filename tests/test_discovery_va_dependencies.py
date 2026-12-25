import unittest

from scripts.discovery_ky import ZIP_FIELD, partial_zips
from scripts.discovery_va_dependencies import area


class Dependencies(unittest.TestCase):
    def test_fairfax_city_vs_county(self):
        self.assertIn("state name locality", area("51600", []))
        self.assertIn("address required", area("51059", ["22101"]))
        with self.assertRaises(ValueError):
            area("51059", [])

    def test_omitted(self):
        self.assertIn("omits", area("51610", []))
        self.assertIn("omits", area("51107", ["20041", "20598"]))

    def test_multiset_cannot_assign_kaiser_counties(self):
        name = "Kaiser Foundation Health Plan of the Mid-Atlantic States"
        entries = {
            k: {"Partial County": "Yes", ZIP_FIELD: "22408,22407"}
            for k in ["51033", "51047"]
        }

        def split(a, b):
            va = {
                k: {"carriers": [{"name": name, "zips": [z]}]}
                for k, z in [("51033", a), ("51047", b)]
            }
            return partial_zips("95185", entries, va)

        self.assertNotEqual(split("22408", "22407"), split("22407", "22408"))
        with self.assertRaises(ValueError):
            split("22408", "22408")

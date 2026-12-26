import unittest

from scripts.discovery_release import catalog_rows
from scripts.discovery_supplement import benefits, consistent, pharmacy, same_zips, url


class ReleaseTests(unittest.TestCase):
    def test_county_resolution(self):
        data = {
            "state": "XX",
            "base_year": 2026,
            "counties": {"01001": ["A", "1", "a"], "01002": ["B", "2", "a"]},
            "catalogs": {
                "XX/a": {"year": 2026, "plans": [{"id": "1"}]},
                "XX27/01001": {"year": 2027, "plans": [{"id": "1"}]},
            },
        }
        self.assertEqual(
            [k for k, _ in catalog_rows(data)],
            [
                ("XX", 2026, "1", "01001"),
                ("XX", 2027, "1", "01001"),
                ("XX", 2026, "1", "01002"),
            ],
        )
        data["catalogs"]["XX/a"]["plans"].append({"id": "1"})
        with self.assertRaises(ValueError):
            list(catalog_rows(data))

    def test_premiums(self):
        rec = {
            "monthly_cents": {"individual": 2, "couple": 4, "parent": 3, "family": 5}
        }
        self.assertTrue(consistent([2, 4, 3, 3, 3, 5, 5, 5], rec))
        self.assertFalse(consistent([2, 4, 3, 3, 4, 5, 5, 5], rec))
        self.assertFalse(consistent([2, 4, 3, 5], rec))
        self.assertTrue(consistent([1, None, 3], {"monthly_cents": [1, 2, 3]}))

    def test_zip(self):
        self.assertTrue(same_zips(["01011", "01010"], "01010, 01011"))
        self.assertFalse(same_zips(["01011"], "01010, 01011"))
        self.assertFalse(same_zips([], "01011"))
        self.assertFalse(same_zips(["01011"], ""))

    def test_urls(self):
        for s in (
            "http://example.org",
            "https://user@example.org",
            "https://example.org/?token=abc",
            "https://example.org/#access",
            "file:///x",
        ):
            self.assertIsNone(url(s))
        self.assertEqual(
            url("https://example.org/a#page=2"), "https://example.org/a#page=2"
        )

    def test_design(self):
        raw = '{"id":"X-01","source":"https://example.org/a","benefits":{"Visit":"$10"},"ded":[1],"max":[2]}'
        self.assertEqual(
            [k for k, _ in benefits(raw, "X", "a")],
            ["plan_references", "standard_benefits"],
        )
        with self.assertRaises(ValueError):
            list(benefits(raw, "Y", "a"))
        with self.assertRaises(ValueError):
            pharmacy({"variant": "X-02"})

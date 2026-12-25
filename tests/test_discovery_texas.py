"""Texas network audit controls."""

import unittest

from scripts.discovery_texas import matches, pattern


def record(ids, when, tiers):
    return {
        "last_updated_on": when,
        "plans": [
            {
                "plan_id_type": "HIOS-PLAN-ID",
                "plan_id": k,
                "network_tier": t,
                "years": [2027],
            }
            for k in ids
            for t in tiers
        ],
    }


class Texas(unittest.TestCase):
    def test_harbor_group(self):
        ids = {k: {"area": "one"} for k in "abcd"}
        r = record(ids, "2026-12-07", ["PREFERRED"])
        self.assertEqual(pattern(r, "37758", ids), "a b c d")
        ids["d"]["area"] = "two"
        with self.assertRaises(ValueError):
            pattern(r, "37758", ids)

    def test_dual_labels(self):
        r = record(["a"], "2026-10-29", ["PREFERRED", "NON-PREFERRED"])
        self.assertEqual(pattern(r, "27248", {"a": {}}), "a")
        r["plans"][1]["years"] = [2026]
        with self.assertRaises(ValueError):
            pattern(r, "27248", {"a": {}})

    def test_names(self):
        self.assertTrue(matches("27248TX0010026", "Select", "Select Fort Bend"))
        self.assertFalse(matches("27248TX0010019", "Select", "Select Fort Bend"))
        self.assertTrue(
            matches("27248TX0010018", "Premier Brone 018", "Premier Bronze 018")
        )
        self.assertFalse(
            matches("27248TX0010003", "Premier Brone 003", "Premier Bronze 003")
        )

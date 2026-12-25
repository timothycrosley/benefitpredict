import unittest

from scripts.discovery_market_scope import audit, compact, sha


class TestScope(unittest.TestCase):
    def test_mixed(self):
        base = "12345XX0010001"
        doc = {
            "reporting_structure": [
                {
                    "reporting_plans": [
                        {
                            "plan_id": base + suffix,
                            "plan_id_type": "hios",
                            "plan_market_type": market,
                        }
                    ],
                    "in_network_files": [
                        {"location": "https://example.org/rate?private=1"}
                    ],
                }
                for suffix, market in [
                    ("01", "Group"),
                    ("", "individual"),
                    ("-02", "individual"),
                    ("000", "group"),
                ]
            ]
        }
        data = compact({"inputs": {"pin": audit(doc, {base})}})
        rows = data["inputs"]["pin"]["rows"]
        self.assertEqual(
            [(r["structure"], r["market"]) for r in rows],
            [(0, "Group"), (1, "individual"), (2, "individual")],
        )
        self.assertEqual(len(data["link_sets"]), 1)
        self.assertEqual(
            data["link_sets"][rows[0]["link_set"]],
            [sha(b"https://example.org/rate?private=1")],
        )
        self.assertNotIn("private", str(data))

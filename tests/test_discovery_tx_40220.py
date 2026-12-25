import unittest

from scripts.discovery_tx_40220 import IDS, routes


class TestTX(unittest.TestCase):
    def test_empty(self):
        group = {
            "plan_name": "Example",
            "plan_id_type": "HIOS",
            "plan_market_type": "individual",
            "issuer_name": "A",
        }
        plans = [dict(group, plan_id=p) for p in sorted(IDS)]
        d = {
            "reporting_entity_name": "A",
            "reporting_structure": [
                {
                    "reporting_plans": plans,
                    "in_network_files": [],
                    "allowed_amount_file": {"location": "example"},
                }
            ],
        }
        self.assertEqual(routes(d)["Example"]["in_network"], [])
        plans[0]["plan_market_type"] = "group"
        with self.assertRaises(ValueError):
            routes(d)
        plans[1]["plan_market_type"] = "group"
        self.assertEqual(routes(d), {})

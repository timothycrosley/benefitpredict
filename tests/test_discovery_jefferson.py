import unittest

from scripts.discovery_jefferson import plan


class JeffersonTest(unittest.TestCase):
    def test_mixed_products(self):
        key = "total-gold-ppo-on-exchange"
        data = {
            "id": "19702PA0010008",
            "name": "Jefferson Health Plans + Total + Gold + PPO",
            "network": "In-network PPO",
            "links": {
                "Summary of benefits": "https://www.jeffersonhealthplans.com/content/dam/jeffersonhealthplans/documents/sbc/2027/jefferson-health-plans-"
                + key
                + "-pa.pdf",
                "County rates": "https://www.pa.gov/example/plan-year-2027/individual-market/pic-rate-change-decision-indv-mkt.pdf#page=80",
            },
        }
        self.assertEqual(
            plan(data, {key: "example"})["issuer"], "Partners Insurance Company, Inc."
        )
        with self.assertRaises(ValueError):
            plan({**data, "network": "Tier 1 Enhanced"}, {key: "example"})
        with self.assertRaises(ValueError):
            plan({**data, "id": "93909PA0010001"}, {key: "example"})

import csv
import json
import unittest
from io import BytesIO, StringIO

from scripts.discovery_nd import PRODUCT, titles
from scripts.discovery_nd_terms import HEADER, ISSUER, price, scan


def terms():
    return {
        "billing_class": "professional",
        "negotiated_type": "negotiated",
        "negotiated_rate": 45.5,
        "setting": "outpatient",
        "expiration_date": "9999-12-31",
        "service_code": ["11", "12"],
    }


class TestNorthDakota(unittest.TestCase):
    def test_schedule(self):
        plans = [
            {
                "plan_id": PRODUCT,
                "plan_id_type": "hios",
                "plan_market_type": "individual",
                "plan_name": f"plan {i}:{ISSUER}:320000005202",
                "issuer_name": ISSUER,
            }
            for i in range(10)
        ]
        self.assertEqual(len(titles({"reporting_plans": plans})), 10)
        plans[0]["plan_name"] = plans[0]["plan_name"].replace("5202", "5200")
        with self.assertRaises(ValueError):
            titles({"reporting_plans": plans})

    def test_modifiers(self):
        self.assertEqual(price("99395", terms())[-1], 4550)
        modified = {**terms(), "billing_code_modifier": ["AF"]}
        self.assertIsNone(price("99203", modified))
        self.assertEqual(price("99214", modified)[1], "AF")
        self.assertIsNone(price("99214", {**modified, "service_code": ["22"]}))
        self.assertIsNone(price("99214", {**modified, "expiration_date": "2026-12-31"}))

    def test_network_and_billing(self):
        provider = {
            "provider_group_id": 8,
            "network_name": [HEADER],
            "provider_groups": [
                {"npi": [1000000000], "tin": {"type": "ein", "value": "00-0000021"}}
            ],
        }
        data = {
            "reporting_entity_name": ISSUER,
            "provider_references": [provider],
            "in_network": [
                {
                    "billing_code_type": "CPT",
                    "billing_code": "99395",
                    "negotiation_arrangement": "ffs",
                    "negotiated_rates": [
                        {"provider_references": [8], "negotiated_prices": [terms()]}
                    ],
                }
            ],
        }

        def audit():
            result = StringIO()
            scan(
                BytesIO(json.dumps(data).encode()),
                2,
                {1000000000: {("38001", "primary")}},
                {},
                csv.writer(result),
            )
            return result.getvalue()

        self.assertIn("38001,primary,99395", audit())
        self.assertNotIn("0000021", audit())
        provider["provider_groups"][0]["tin"]["type"] = "npi"
        self.assertFalse(audit())
        provider["network_name"].append("Participating")
        with self.assertRaises(ValueError):
            audit()

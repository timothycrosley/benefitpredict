import json
import unittest
from io import BytesIO

from scripts.discovery_capital import support
from scripts.discovery_capital_rates import compare, scan


class TestCapital(unittest.TestCase):
    def test_lancaster(self):
        docs = [
            {"docName": k, "docurl": "https://capitalbluecross.widen.net/example"}
            for k in (
                "Summary of benefits and coverage",
                "Highlight sheet",
                "Benefit contract",
            )
        ]
        docs.append(
            {
                "docName": "MyCare Finder",
                "docurl": "https://test.invalid?productCode=PPO&brandCode=CAPBC",
            }
        )
        d = {
            "productType": "PPO",
            "county": "Available in all Capital counties except Lancaster",
            "PlanDocuments": docs,
        }
        r = support("Gold PPO", d, "All (excluding Lancaster)", {"42071", "42001"}, {})
        self.assertEqual(r["fips"], ["42001"])
        with self.assertRaises(ValueError):
            support("Gold PPO", d, "All", {"42071", "42001"}, {})

    def test_stream(self):
        p = {
            "setting": "outpatient",
            "billing_class": "professional",
            "negotiated_type": "negotiated",
            "negotiated_rate": 42,
            "expiration_date": "2027-12-31",
            "service_code": ["11"],
        }
        case = {
            "provider_references": [
                {
                    "provider_group_id": 1,
                    "network_name": ["demo"],
                    "provider_groups": [
                        {
                            "npi": [1000000000],
                            "tin": {"type": "ein", "value": "00-0000001"},
                        }
                    ],
                }
            ],
            "in_network": [
                {
                    "negotiation_arrangement": "ffs",
                    "billing_code_type": "CPT",
                    "billing_code": "99213",
                    "negotiated_rates": [
                        {"provider_references": [1], "negotiated_prices": [p]}
                    ],
                }
            ],
        }

        def run():
            return scan(
                BytesIO(json.dumps(case).encode()), {1000000000: {("42001", "primary")}}
            )[1]

        a = run()
        self.assertEqual(compare(a, a)["same_amount"], 1)
        p["negotiated_rate"] = 43
        self.assertEqual(compare(a, run())["different_amount"], 1)
        p["billing_code_modifier"] = ["25"]
        self.assertEqual(run(), {})

    def test_billing_namespaces(self):
        from scripts.discovery_capital_rates import match_price

        fields = {
            "billing_class": "professional",
            "negotiated_type": "negotiated",
            "negotiated_rate": 42,
            "expiration_date": "2027-12-31",
            "setting": "both",
            "service_code": ["11"],
        }
        item = {"negotiation_arrangement": "ffs"}
        self.assertIsNone(match_price(item, fields))
        self.assertEqual(match_price(item, fields, True)[-1], 4200)
        self.assertIsNone(
            match_price(item, {**fields, "service_code": ["11", "21"]}, True)
        )
        key = (
            "42001",
            "primary",
            "99213",
            "negotiated",
            1000000000,
            "2027-12-31",
            "11",
            ("demo",),
        )
        examples = {
            (42, *key): 4200,
            (-1000000000, *key): 4200,
            (-1000000001, *key): 4200,
        }
        parity = compare(examples, examples)["typed_parity"]
        for label in ("ein", "npi_same", "billing_npi_only"):
            self.assertEqual(parity[label + "_equal"], 1)

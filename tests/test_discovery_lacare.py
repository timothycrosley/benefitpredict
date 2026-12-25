"""Exercise LA Care's institutional and attribution gates on invented records."""

import unittest

from scripts.discovery_lacare import eligible, opportunities, sample

PRICE = {
    "billing_class": "institutional",
    "negotiated_type": "fee schedule",
    "setting": "both",
    "billing_code_modifier": [""],
    "negotiated_rate": 1,
    "expiration_date": "9999-12-31",
}


class LACareTest(unittest.TestCase):
    def test_first_service(self):
        self.assertTrue(eligible(PRICE))
        for key, value in [
            ("negotiated_rate", 0),
            ("billing_code_modifier", ["QW"]),
            ("service_code", ["11"]),
            ("expiration_date", "2026-12-31"),
            ("billing_class", "professional"),
            ("setting", "inpatient"),
            ("negotiated_type", "percentage"),
        ]:
            with self.subTest(key=key):
                self.assertFalse(eligible({**PRICE, key: value}))

    def test_one_group_and_county(self):
        group = {"provider_group_id": 1, "provider_groups": [{"npi": [1234567890]}]}
        rate = {"provider_references": [1], "negotiated_prices": [PRICE]}
        row = {
            "negotiation_arrangement": "ffs",
            "billing_code_type": "CPT",
            "billing_code": "12345",
            "negotiated_rates": [rate],
        }
        table = {"provider_references": [group], "in_network": [row]}

        def filtered(local=True):
            return list(
                opportunities(table, {"12345"}, {"1234567890"} if local else set())
            )

        self.assertEqual(len(filtered()), 1)
        self.assertFalse(filtered(False))
        rate["provider_references"] = [1, 2]
        self.assertFalse(filtered())
        rate["provider_references"] = [1]
        table["provider_references"] = [group, group]
        self.assertFalse(filtered())
        table["provider_references"] = [group]
        group["provider_groups"][0]["npi"].append(1234567891)
        self.assertFalse(filtered())

    def test_scan_limits(self):
        opts = [
            {"file": f"lac-{k}", "positive_linked_dollars": "5", "bytes": "24000000"}
            for k in ["S1", "S2", "G2", "G1", "G3"]
        ]
        self.assertEqual(
            [r["file"] for r in sample(opts)], ["lac-S1", "lac-G1", "lac-G2"]
        )

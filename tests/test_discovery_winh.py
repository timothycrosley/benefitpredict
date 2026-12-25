"""Keep WI professional rates confined to the exact payer roster."""

import unittest
from decimal import Decimal

from scripts.discovery_winh import approved, match, roles


class ProfessionalTests(unittest.TestCase):
    def test_rate_terms(self):
        item = {
            "billing_code": "99214",
            "billing_code_type": "CPT",
            "negotiation_arrangement": "ffs",
        }
        p = {
            "negotiated_type": "fee schedule",
            "billing_class": "professional",
            "negotiated_rate": Decimal("37.10"),
            "expiration_date": "9999-12-31",
            "service_code": ["11", "22"],
        }
        self.assertTrue(approved(item, p))
        for k, v in [
            ("negotiated_type", "percentage"),
            ("billing_class", "institutional"),
            ("negotiated_rate", Decimal("10.001")),
            ("expiration_date", "2015-01-01"),
            ("service_code", ["22"]),
            ("billing_code_modifier", ["26"]),
        ]:
            self.assertFalse(approved(item, {**p, k: v}))

    def test_directory_specialty_and_registry_taxonomy(self):
        self.assertEqual(roles("207X00000X", ["Orthopaedic Surgery"]), {"specialist"})
        self.assertFalse(roles("363LF0000X", ["Orthopaedic Surgery"]))
        self.assertFalse(roles("207X00000X", ["Behavioral Health"]))
        self.assertEqual(roles("101Y00000X", ["Behavioral Health"]), {"mental"})

    def test_plans_street_and_payer_group_must_intersect(self):
        registry = {
            "A": ("2", "55087", "54911", "APPLETON", "", "Example"),
            "B": ("1", "55087", "54911", "APPLETON", "207X00000X", ""),
        }
        term = {"code": "99214"}
        proof = {
            "A": [
                ({"street"}, {"shared", "other"}, {"billing"}, "2026-01-12", "THERAPY")
            ],
            "B": [
                ({"street"}, {"shared", "different"}, {"specialist"}, "2026-02-01", "")
            ],
        }
        together = [(term, {"A", "B"})]
        separate = [(term, {"A"}), (term, {"B"})]
        hits = match(together, registry, proof)
        self.assertEqual(
            [(r["plan_id"], r["clinicians"]) for r in hits], [("shared", 1)]
        )
        self.assertEqual(match(separate, registry, proof), [])
        proof["A"][0][0].clear()
        self.assertEqual(match(together, registry, proof), [])

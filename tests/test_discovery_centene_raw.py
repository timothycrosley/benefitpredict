"""Use synthetic rate terms and invented billing identities only."""

import io
import unittest

import ijson

from scripts.discovery_centene_compare import agrees
from scripts.discovery_centene_ranges import specialty
from scripts.discovery_centene_raw import references


class TestOriginal(unittest.TestCase):
    def test_legal(self):
        events = ijson.parse(
            io.BytesIO(
                b'{"provider_references":[{"provider_group_id":25,"network_name":["example"],"provider_groups":[{"npi":[1,2],"tin":{"value":"x","business_name":"Demo","type":"ein"}}]}]}'
            )
        )
        _, found, names = references(
            events, {25: {1, 2}}, {(25, 1): {("x", "Demo")}, (25, 2): {("x", "Other")}}
        )
        self.assertEqual(names[25], ["example"])
        self.assertEqual(found[25, 1], [True])
        self.assertEqual(found[25, 2], [False])

    def test_specialty(self):
        r = {
            "term": {"billing_code": "90832"},
            "role": "mental",
            "dac": {"specialty": "CLINICAL SOCIAL WORKER"},
        }
        self.assertEqual(specialty(r), "behavioral")
        self.assertEqual(specialty({**r, "role": "primary"}), "hold")

    def test_conditions(self):
        p = {
            "billing_class": "professional",
            "expiration_date": "12/31/9999",
            "negotiated_rate": "7.20",
            "negotiated_type": "negotiated",
            "service_code": ["11"],
            "setting": "outpatient",
        }
        a = {
            "conditions": [False],
            "arrangement": "ffs",
            "rate_fields": ["negotiated_prices", "provider_references"],
            "item_fields": [
                "billing_code",
                "billing_code_type",
                "billing_code_type_version",
                "description",
                "name",
                "negotiated_rates",
                "negotiation_arrangement",
            ],
            "prices": [p],
            "price_fields": [sorted(p)],
        }
        row = {"single_bill": True, "group": 1, "labels": ["a"], "raw": [a]}
        term = {"provider_group_id": 1, "labels": ["a"], "negotiated_rate": 7.2}
        self.assertTrue(agrees(row, term))
        for update in [
            {"conditions": [True]},
            {"prices": [p, p]},
            {"prices": [{**p, "service_code": ["11", "22"]}]},
            {"price_fields": [sorted(p) + ["additional_information"]]},
        ]:
            self.assertFalse(agrees({**row, "raw": [{**a, **update}]}, term))
        self.assertFalse(agrees({**row, "single_bill": False}, term))

        for pos in ("20", "23"):
            visit = {**row, "raw": [{**a, "prices": [{**p, "service_code": [pos]}]}]}
            self.assertTrue(agrees(visit, term, pos=pos))
            self.assertFalse(agrees(visit, term))
            self.assertFalse(agrees({**visit, "single_bill": False}, term, pos=pos))

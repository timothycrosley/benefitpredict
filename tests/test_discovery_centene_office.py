"""Synthetic Ambetter billing evidence checks."""

import unittest
from typing import ClassVar

from scripts.discovery_centene_office import isolated, office, products, roles


class TestCenteneOffice(unittest.TestCase):
    site: ClassVar[dict] = {
        "npi": "01",
        "city": "CITY",
        "postal": "12345",
        "state": "IN",
        "street": "100 E FIRST ST",
        "suite": "STE 10",
    }
    dac: ClassVar[dict] = dict(
        site,
        pac="001",
        address_id="02",
        business="Group",
        specialty="FAMILY PRACTICE",
        suite="Suite 10",
        street="100 East First Street",
        suppressed_suite="",
    )
    rate: ClassVar[dict] = {
        "provider_group_id": 2,
        "rate_group_id": 17,
        "npi": "01",
        "tin": "12-3456789",
        "business_name": "Group",
        "billing_code": "99202",
        "multiplicity": 1,
        "tin_type": "ein",
        "service_codes": "11",
        "negotiated_rate": 50.25,
        "negotiated_type": "negotiated",
        "setting": "outpatient",
        "negotiation_arrangement": "ffs",
        "modifiers": "",
        "expiration_date": "12/31/9999",
    }

    def test_address(self):
        self.assertEqual(office(self.site, [self.dac]), self.dac)
        for key, val in [
            ("suite", "STE 11"),
            ("suite", ""),
            ("suppressed_suite", "Y"),
            ("street", "100 W FIRST ST"),
            ("pac", ""),
            ("postal", "11111"),
        ]:
            self.assertIsNone(office(self.site, [dict(self.dac, **{key: val})]))
        self.assertIsNone(office(self.site, [self.dac, dict(self.dac, pac="003")]))

    def test_conflicts(self):
        self.assertEqual(list(isolated([self.rate])), [self.rate])
        for change in [
            {"tin": "22-3456789"},
            {"rate_group_id": 6, "service_codes": "11,22"},
            {"npi": "02", "provider_group_id": 3},
            {"rate_group_id": 88, "service_codes": ""},
        ]:
            self.assertEqual(list(isolated([self.rate, dict(self.rate, **change)])), [])

    def test_terms(self):
        for k, v in [
            ("multiplicity", 2),
            ("tin_type", "npi"),
            ("modifiers", "25"),
            ("negotiated_rate", 0),
            ("negotiated_rate", 15.001),
            ("setting", "both"),
            ("service_codes", "11,22"),
            ("expiration_date", "01/01/2026"),
        ]:
            self.assertFalse(list(isolated([dict(self.rate, **{k: v})])))

    def test_shared_role(self):
        self.assertEqual(
            list(roles(self.rate, ["207Q00000X"], "FAMILY PRACTICE")), ["primary"]
        )
        self.assertFalse(
            list(roles(self.rate, ["207Q00000X", "207RG0100X"], "GASTROENTEROLOGY"))
        )

    def test_ambiguous_product(self):
        rec = {
            "reporting_plans": [
                {
                    "plan_id": "12345IN001",
                    "plan_id_type": "hios",
                    "plan_market_type": "individual",
                    "plan_name": "Ambetter IN Gold",
                }
            ],
            "in_network_files": [{"location": "source"}],
        }

        def run(entries):
            return products(
                "IN",
                "12345",
                {"reporting_structure": entries},
                "source",
                [("12345IN0010001", "Gold")],
            )

        self.assertEqual(run([rec]), {"12345IN0010001": "Gold"})
        with self.assertRaises(ValueError):
            run([rec, rec])

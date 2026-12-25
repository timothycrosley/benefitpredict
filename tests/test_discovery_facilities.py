"""Small fixtures for scoped network, price and regulator checks."""

import hashlib
import unittest
from collections import Counter
from decimal import Decimal

from scripts.discovery_ga_facilities import (
    ALLIANT,
    CARE,
    checked_price,
    eligible,
    hh_match,
    location,
    matched_sites,
    references,
    supported,
)
from scripts.discovery_nvdoi import CARRIER, DETAIL, validate_detail
from scripts.discovery_wellmark import places


class GeorgiaFacilitiesTest(unittest.TestCase):
    def test_preserve_suite(self):
        self.assertTrue(
            location("20 Pine Boulevard, Suite 202") & location("20 Pine Blvd Ste 202")
        )
        self.assertFalse(
            location("20 Pine Boulevard, Suite 202") & location("20 Pine Blvd")
        )
        self.assertFalse(
            location("20 Pine Boulevard, Suite 202") & location("20 Pine Blvd Ste 203")
        )

    def test_hh_service_verification(self):
        a = {
            "zip": "30111",
            "city": "Dallas",
            "address": "1 Main St",
            "state": "GA",
            "phone": "5550101888",
        }
        agency = {
            "state": "GA",
            "zip_code": "30111",
            "citytown": "DALLAS",
            "telephone_number": "555-010-1888",
            "address": "1 MAIN STREET",
            "offers_physical_therapy_services": "No",
            "offers_occupational_therapy_services": "Yes",
            "offers_speech_pathology_services": "No",
        }
        self.assertEqual(supported(hh_match(a, [agency])), {"97165"})
        self.assertIsNone(hh_match(a, [agency, agency]))
        self.assertIsNone(hh_match(dict(a, phone=""), [agency]))

    def test_directory_year_and_tier(self):
        p = {
            "plan_id_type": "HIOS-PLAN-ID",
            "network_tier": "PREFERRED",
            "years": [2026, 2027],
            "plan_id": "p",
        }
        other = dict(p, plan_id="q", years=[2026])
        self.assertEqual(eligible({"plans": [p, other]}, {"p", "q"}), {"p"})
        self.assertFalse(eligible({"plans": [dict(p, network_tier="OTHER")]}, {"p"}))

    def test_references_require_network(self):
        r = {
            "provider_group_id": 7,
            "network_name": ["One"],
            "provider_groups": [
                {"npi": [1, 2], "tin": {"value": "123456789", "type": "ein"}}
            ],
        }
        self.assertEqual(references([r], ["One"], {"2"}), {7: {("2", "123456789")}})
        with self.assertRaises(ValueError):
            references([r], ["Two"], {"2"})

    def test_inpatient_scope_and_fee_rules(self):
        p = {
            "billing_class": "institutional",
            "negotiated_type": "negotiated",
            "negotiated_rate": Decimal("1000.25"),
            "expiration_date": "2027-06-30",
            "service_code": ["21", "51", "61"],
            "setting": "both",
        }
        self.assertEqual(checked_price(p, ALLIANT), (100025, "21,51,61"))
        self.assertIsNone(checked_price(dict(p, service_code=["24"]), ALLIANT))
        self.assertIsNone(checked_price(dict(p, billing_code_modifier=["26"]), ALLIANT))
        self.assertIsNone(checked_price(dict(p, expiration_date="2026-11-30"), ALLIANT))
        self.assertIsNone(checked_price(p, CARE))
        self.assertEqual(
            checked_price(
                dict(p, negotiated_type="fee schedule", setting="", service_code=[]),
                CARE,
            ),
            (100025, ""),
        )

    def test_ambiguous_amount(self):
        locs = {"m": ("13099", "x", frozenset({"s"}), frozenset())}
        rows = {
            ("m", "billing", "97110", 1000, ""),
            ("m", "billing", "97110", 1010, ""),
        }
        self.assertFalse(matched_sites(rows, locs, Counter()))


class NevadaTest(unittest.TestCase):
    def test_approved_detail(self):
        name = "Battle Born Example"
        text = "\n".join(
            [
                f"{CARRIER} {name} Plan Year: 2027 Market Segment: Individual",
                "Medical Deductible: 1500 Metal Tier: Gold Exchange: Yes Drug Deductible: Combined",
                "Rate Status: Approved County: Nye Health Savings: No Approved Cost: $450.25 Age: 21",
            ]
        )
        r = {
            "cells": [
                name,
                "Gold",
                "Yes",
                "No",
                "Nye",
                "",
                "$450.25",
                "1500",
                "Combined",
            ],
            "detail_page": DETAIL,
            "county": "32023",
            "record": "123",
            "reported_plan": "45142NV0100002",
            "linked_plan": None,
            "approval_sha256": hashlib.sha256(text.encode()).hexdigest(),
        }
        old = {
            "id": "45142NV0130002",
            "rates": {"1": [45025] * 51},
            "name": name,
            "metal": "Gold",
            "ded": [1500],
        }
        expected = {
            "county": "32023",
            "name": name,
            "hios_id": r["reported_plan"],
            "release_id": old["id"],
            "rating_area": "1",
        }
        self.assertEqual(validate_detail(r, expected, "Nye County", old), 45025)
        for changed in [
            dict(r, reported_plan=old["id"]),
            dict(r, approval_sha256="wrong"),
            dict(r, county="32003"),
        ]:
            with self.assertRaises(ValueError):
                validate_detail(changed, expected, "Nye County", old)


class IowaTest(unittest.TestCase):
    def test_office_and_urgent_care(self):
        self.assertTrue(places("99213-UC", ["20"]))
        self.assertFalse(places("99213-UC", ["11"]))
        self.assertFalse(places("99213", ["20"]))
        self.assertTrue(places("99213", ["11"]))
        self.assertTrue(places("43235", ["22", "24"]))
        self.assertFalse(places("43235", ["11", "22"]))

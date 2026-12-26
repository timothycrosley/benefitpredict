"""NY QHP contract and panel controls."""

import unittest
from decimal import Decimal

from scripts.discovery_uhcny import SITE, check_plan, check_site, panel, price_check


class NewYorkTests(unittest.TestCase):
    def test_drg_review(self):
        item = {
            "negotiation_arrangement": "ffs",
            "severity_of_illness": "",
            "billing_code": "0788",
        }
        p = {
            "negotiated_type": "negotiated",
            "setting": "inpatient",
            "billing_class": "institutional",
            "expiration_date": "9999-12-31",
            "service_code": [],
            "billing_code_modifier": [],
            "additional_information": "",
            "negotiated_rate": Decimal("1805.35"),
        }
        ref = {"provider_references": [6], "negotiated_prices": [p]}
        self.assertEqual(price_check(item, ref, p), "candidate")
        self.assertEqual(
            price_check(item, ref, {**p, "negotiated_type": "per diem"}), "per diem"
        )
        self.assertEqual(
            price_check(item, ref, {**p, "negotiated_rate": 250001}), "outside limit"
        )
        for field, value in [
            ("additional_information", "conditional"),
            ("setting", "both"),
            ("service_code", ["21"]),
            ("billing_code_modifier", ["26"]),
            ("expiration_date", "2025-12-31"),
        ]:
            with self.assertRaises(ValueError):
                price_check(item, ref, {**p, field: value})

    def test_shared_nonflat_schedule_is_flagged(self):
        rows = {
            (g, c): (amount, "9999")
            for g in (6, 260)
            for c, amount in [("101", 10), ("102", 11)]
        }
        rows[99, "101"] = (28, "9999")
        self.assertEqual(panel(rows), {6: [260], 260: [6]})

    def test_child_only_plan_and_wrong_indicator(self):
        p = {
            "plan_id": "54235NY0010001",
            "pnds": "0149",
            "indicator": 1,
            "company_network": "NYN001/UHC Compass",
            "serff": "UHLC-134947070",
            "issuer": "UnitedHealthcare",
            "child_only": True,
        }
        self.assertFalse(check_plan(p))
        with self.assertRaises(ValueError):
            check_plan({**p, "indicator": 2})

    def test_site_requires_individual_qhp_hospital_inpatient(self):
        proof = {
            "county": "Suffolk",
            "zip": "11743",
            "location": [
                "UnitedHealthcare of New York Inc. (location)",
                "HUNTINGTON HOSPITAL",
                "270 PARK AVE",
                "HUNTINGTON, NY 11743",
            ],
            "reported": "United Healthcare - Individual Marketplace QHP data submitted on Dec 07, 2026",
            "refreshed": "12/17/2026",
            "service": "Hospital Inpatient",
        }
        args = (SITE[821], "HUNTINGTON", "270 PARK AVENUE")
        self.assertEqual(check_site(proof, *args)["ccn"], "330045")
        for key, value in [
            ("service", "Clinic"),
            ("county", "Nassau"),
            ("reported", "United Healthcare - Medicaid"),
        ]:
            with self.assertRaises(ValueError):
                check_site({**proof, key: value}, *args)

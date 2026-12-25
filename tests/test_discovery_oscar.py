"""Synthetic checks for issuer tiers, negotiated terms and exact DAC joins."""

import unittest
from decimal import Decimal

from scripts.discovery_oscar import check_plan, valid
from scripts.discovery_oscar_dac import match
from scripts.discovery_oscar_roster import preferred


class OscarTests(unittest.TestCase):
    def test_office_conditions(self):
        p = {
            "billing_class": "professional",
            "setting": "both",
            "service_code": ["03", "11"],
            "negotiated_type": "negotiated",
            "expiration_date": "2028-01-01",
            "negotiated_rate": Decimal("80.35"),
        }
        self.assertTrue(valid(p))
        for k, v in [
            ("setting", "inpatient"),
            ("billing_class", "institutional"),
            ("service_code", ["CSTM-00"]),
            ("service_code", ["11", "CSTM-00"]),
            ("billing_code_modifier", ["25"]),
            ("additional_information", "limited"),
            ("negotiated_type", "percentage"),
            ("expiration_date", "2027-01-01"),
            ("negotiated_rate", Decimal("10.015")),
        ]:
            self.assertFalse(valid({**p, k: v}))

    def test_absent_or_different_membership(self):
        a = {
            "plan_id_type": "HIOS-PLAN-ID",
            "plan_id": "P",
            "years": [2027],
            "network_tier": "PREFERRED",
        }
        self.assertEqual(preferred({"plans": [a, a]}, ["P"]), ["P"])
        for k, v in [
            ("years", [2026]),
            ("network_tier", "OTHER"),
            ("plan_id_type", "OTHER"),
            ("plan_id", "Q"),
        ]:
            self.assertFalse(preferred({"plans": [{**a, k: v}]}, ["P"]))

    def test_street_suite(self):
        a = {
            "state": "TN",
            "npi": "NPI",
            "postal": "12345",
            "city": "Town",
            "street": "123 EXAMPLE ST",
            "suite": "STE 2",
            "business": "Practice",
            "suppressed_suite": "",
        }
        self.assertTrue(match(a, dict(a, street="123 Example Street")))
        for key, value in [
            ("suppressed_suite", "Y"),
            ("street", "124 EXAMPLE ST"),
            ("suite", "STE 3"),
            ("npi", "X"),
            ("postal", "12346"),
            ("city", "Other"),
            ("business", ""),
        ]:
            self.assertFalse(match(a, {**a, key: value}))

    def test_reject_tier_drift(self):
        pid = "29341OH0100050"
        row = {
            "PlanId": pid + "-01",
            "HIOSProductId": pid[:10],
            "NetworkId": "OHN001",
            "ServiceAreaId": "OHS001",
            "PlanEffectiveDate": "2027-01-01",
            "PlanExpirationDate": "2027-12-31",
            "QHPNonQHPTypeId": "Both",
            "PlanMarketingName": "Bronze Classic Standard",
            "MultipleInNetworkTiers": "No",
            "URLForSummaryofBenefitsCoverage": "doc",
            "PlanType": "HMO",
        }
        p = {
            "marketing_name": row["PlanMarketingName"],
            "plan_id": pid,
            "years": [2027],
            "plan_id_type": "HIOS-PLAN-ID",
            "network": [{"network_tier": "PREFERRED"}],
        }
        self.assertFalse(check_plan(row, "OH", "doc", p)["tiered"])
        with self.assertRaises(ValueError):
            check_plan(dict(row, MultipleInNetworkTiers="Yes"), "OH", "doc", p)
        with self.assertRaises(ValueError):
            check_plan(dict(row, PlanId=pid + "-00"), "OH", "doc", p)

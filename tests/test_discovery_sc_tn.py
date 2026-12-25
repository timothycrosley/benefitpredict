"""Synthetic controls for SC and TN screening."""

import unittest

from scripts import discovery_sc_tn as st


class Review(unittest.TestCase):
    def test_medical_tier(self):
        def plan(*tiers):
            return {
                "years": [2027],
                "plan_id_type": "HIOS-PLAN-ID",
                "network": [{"network_tier": t} for t in tiers],
            }

        self.assertEqual(
            st.med_tier(plan("VISIONBLUE", "BLUE-NETWORK-E", "DENTALBLUE")),
            "BLUE-NETWORK-E",
        )
        for bad in [
            plan("DENTALBLUE"),
            plan("BLUE-NETWORK-E", "BLUE-NETWORK-S"),
            plan("Other"),
        ]:
            with self.assertRaises(ValueError):
                st.med_tier(bad)

    def test_directory(self):
        pair = {
            "years": [2027],
            "plan_id_type": "HIOS-PLAN-ID",
            "network_tier": "PREFERRED",
            "plan_id": "a",
        }
        self.assertEqual(
            st.preferred(
                {
                    "plans": [
                        pair,
                        {**pair, "plan_id": "b", "years": [2026]},
                        {**pair, "plan_id": "c", "network_tier": "OTHER"},
                        {**pair, "plan_id": "d", "plan_id_type": "EIN"},
                    ]
                }
            ),
            {"a"},
        )

    def test_modifiers_and_sites(self):
        self.assertEqual(st.classify("", "institutional", "24"), "facility_24")
        self.assertEqual(st.classify("00", "professional", "11"), "literal_00")
        for bad in [
            ("00,29", "professional", "11"),
            ("", "professional", "24"),
            ("", "institutional", "21"),
            ("", "institutional", "22,24"),
            ("00", "institutional", "24"),
        ]:
            self.assertIsNone(st.classify(*bad))

    def test_prior_codes_need_eligibility(self):
        p = {
            "prior_basket_codes": {"45001": ["11111"]},
            "held_service_counts": {"45001": {"facility_24": {"11111": 1, "22222": 2}}},
        }
        r = {"county": "45001", "prior_route": "linked"}
        st.annotate(r, p)
        self.assertEqual(r["facility_24_outside_prior"], 1)
        r["prior_route"] = None
        st.annotate(r, p)
        self.assertEqual(r["facility_24_outside_prior"], 2)

    def test_document_and_scope(self):
        plans = {
            i: {
                "amount_conflict": True,
                "network": "TNN003",
                "sbc": st.SBC_URL,
                "name": "B19E $60 PCP",
                "cms_name": "B19E $65 PCP",
            }
            for i in range(8)
        }
        text = "01/01/2027- 12/31/2027 Bronze B19E Network E\nPrimary care visit to treat an  $65 copayment/visit,\nline\n Deductible does not apply"
        self.assertEqual(st.verify_sbc(plans, text)["pcp_in_network_copay_cents"], 6500)
        for wrong in [text.replace("$65", "$60"), text.replace("2027", "2026")]:
            with self.assertRaises(ValueError):
                st.verify_sbc(plans, wrong)
        plans[0]["network"] = "TNN001"
        with self.assertRaises(ValueError):
            st.verify_sbc(plans, text)

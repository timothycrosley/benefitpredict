import unittest

from scripts.discovery_avera import scope, sponsors
from scripts.discovery_together import links


class Family(unittest.TestCase):
    def test_scope(self):
        p = {
            "billing_class": "both",
            "setting": "both",
            "service_code": ["CSTM-00"],
            "expiration_date": "2027-04-30",
        }
        self.assertEqual(scope(p, "2027-04-30"), "CSTM-00")
        for k, v in (
            ("billing_class", "institutional"),
            ("setting", "outpatient"),
            ("service_code", ["11"]),
            ("expiration_date", "2026-12-31"),
        ):
            with self.assertRaises(ValueError):
                scope({**p, k: v}, "2027-04-30")

    def test_exchange(self):
        p = {
            "plan_sponsor_name": "On Exchange DirectConnect Gold SD RA2",
            "plan_id_type": "EIN",
            "plan_market_type": "individual",
            "issuer_name": "Avera Health Plans",
            "plan_name": "Avera Health Plans: Individual On Exchange",
        }
        rows = [
            p,
            dict(p, plan_sponsor_name="Off Exchange DirectConnect Gold SD RA1"),
            dict(p, plan_sponsor_name="On Exchange DirectConnect Gold IA RA1"),
        ]
        self.assertEqual(
            sponsors({"reporting_plans": rows}, "DirectConnect"),
            {"DirectConnect Gold": {"2"}},
        )
        with self.assertRaises(ValueError):
            sponsors(
                {"reporting_plans": [dict(p, plan_market_type="group")]},
                "DirectConnect",
            )

    def test_together(self):
        values = {"33709PA163" + str(i).zfill(4): {} for i in range(16)}
        for k, r in values.items():
            r.update(
                cms={
                    "hios_id": k,
                    "service_area": "PAS005",
                    "network": "PAN006",
                    "plan_type": "EPO",
                    "exchange": "Both",
                    "name": "Together Blue with AHN EPO Gold",
                },
                index_schedules=[],
            )
        self.assertEqual(len(links(values)), 16)
        values["33709PA1630000"]["index_schedules"].append("new")
        with self.assertRaises(ValueError):
            links(values)

import io
import json
from unittest import TestCase

from scripts.discovery_uhc_behavioral import audit


class Markets(TestCase):
    def test_hios_market(self):
        def group(market, location):
            return {
                "reporting_plans": [
                    {
                        "plan_market_type": market,
                        "plan_id_type": "HIOS",
                        "plan_name": "Optum-Everycare-Provider-Network",
                    }
                ],
                "in_network_files": [{"location": location}] if location else [],
            }

        data = {
            "reporting_structure": [
                group("group", "Behavior-Health_P3"),
                group("individual", ""),
                group("individual", "Optum-Health-Behavioral-Services--OHBS-_5"),
            ]
        }
        n, _, counts = audit(io.BytesIO(json.dumps(data).encode()))
        self.assertEqual(n, 3)
        self.assertEqual(counts["P3", "group", "HIOS"], 1)
        self.assertEqual(counts["P3", "individual", "HIOS"], 0)
        self.assertEqual(counts["OHBS", "individual", "HIOS"], 1)
        self.assertEqual(counts["Everycare no file", "individual", "HIOS"], 1)

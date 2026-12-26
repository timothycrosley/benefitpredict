"""Idaho identity and price evidence must fail closed."""

import unittest

from scripts.discovery_idaho import AGES, county_rates, different
from scripts.discovery_idaho_routes import evidence, header


class IdahoTest(unittest.TestCase):
    def test_doi_rate_table(self):
        text = (
            "Rates by Metal Level - Ada County age 40 2027 Plan Name tableizer-table"
            "<tr><td>Gold</td><td></td><td></td></tr>"
            "<tr><td>Insurer</td><td>Gold Off Exchange</td><td>$9.99</td></tr>"
        )
        row = "<tr><td>Insurer</td><td>Gold &amp; Vision</td><td>$1,234.56</td></tr>"
        self.assertEqual(
            county_rates(text + row, "Ada County"),
            {("Insurer", "Gold & Vision", "Gold"): 123456},
        )
        with self.assertRaises(ValueError):
            county_rates(text + row, "Boise County")
        with self.assertRaises(ValueError):
            county_rates(text + row + row, "Ada County")

    def test_age_anchor(self):
        data = dict.fromkeys(AGES, 100)
        data["18"] = 101
        self.assertEqual(different([100] * 51, data), {"18": (100, 101)})
        data["40"] = 101
        with self.assertRaises(ValueError):
            different([100] * 51, data)
        del data["0-14"]
        with self.assertRaises(ValueError):
            different([100] * 51, data)

    def test_dental_and_rental_excluded(self):
        row = {
            "reporting_plans": [
                {
                    "plan_id": "44648ID1290028",
                    "plan_id_type": "hios",
                    "plan_market_type": "individual",
                    "plan_name": "PREF Bronze",
                }
            ],
            "in_network_files": [{"location": "local", "description": "Dental"}],
        }
        self.assertFalse(evidence(row, "IPPO", "local"))
        row["in_network_files"][0]["description"] = "Preferred - Idaho"
        self.assertFalse(evidence(row, "IPPO", "rental"))
        self.assertEqual(
            evidence(row, "IPPO", "local"), {"44648ID1290028": "PREF Bronze"}
        )
        row["reporting_plans"][0]["plan_market_type"] = "group"
        self.assertFalse(evidence(row, "IPPO", "local"))

    def test_moda_standard_only(self):
        plan = {
            "plan_id": "80588ID0010010",
            "plan_id_type": "hios",
            "plan_market_type": "individual",
            "plan_name": "Idaho Individual YHI:Silver",
        }
        row = {"reporting_plans": [plan], "in_network_files": [{"location": "local"}]}
        self.assertIn(plan["plan_id"], evidence(row, "0292", "local"))
        for label in [
            "Idaho Individual Direct:Silver",
            "Idaho Individual YHI:Silver OOA",
            "Idaho Individual YHI:Silver AI/AN Limited",
        ]:
            plan["plan_name"] = label
            self.assertFalse(evidence(row, "0292", "local"))

    def test_molina_cross_market(self):
        data = b'{"reporting_entity_name":"Molina-Healthcare-of-Idaho","last_updated_on":"2026-11-19","network_name":["KY NETWORK","ID NETWORK"]}'
        self.assertEqual(header(data)["labels"], ["ID NETWORK", "KY NETWORK"])
        with self.assertRaises(ValueError):
            header(data.replace(b"Idaho", b"Ohio"))

"""Negative controls for facility billing identities and hospital price terms."""

import unittest

from scripts.discovery_methodist import KEY, NOT_USED, screen
from scripts.discovery_uhc import ENTITY, TOC, billing, exchange
from scripts.discovery_uhcnj import hospital_roles, identity


class Disclosures(unittest.TestCase):
    def test_exchange_file_role(self):
        plan = {
            "issuer_name": ENTITY,
            "plan_name": "Alabama-Provider-Network",
            "plan_id_type": "HIOS",
            "plan_market_type": "individual",
            "plan_id": "69461AL011",
        }
        file = {
            "location": TOC.removesuffix("_index.json")
            + "_Insurer_Alabama-Provider-Network_ALNETWORKEXGN_in-network-rates.json.gz"
        }
        local = {"reporting_plans": [plan], "in_network_files": [file]}
        index = {
            "reporting_entity_name": ENTITY,
            "reporting_entity_type": "Insurer",
            "last_updated_on": "2027-01-01",
            "version": "2.0.0",
            "reporting_structure": [local],
        }
        self.assertEqual(exchange(index)["AL"]["69461AL011"]["position"], 0)
        with self.assertRaises(ValueError):
            exchange(
                {**index, "reporting_entity_name": ENTITY.replace("United-", "United")}
            )
        with self.assertRaises(ValueError):
            exchange({**index, "reporting_structure": [local, local]})
        plan["plan_market_type"] = "group"
        with self.assertRaises(ValueError):
            exchange(index)
        plan["plan_market_type"] = "individual"
        file["location"] = file["location"].replace("ALNETWORKEXGN", "NANETWORKEXGN")
        with self.assertRaises(ValueError):
            exchange(index)

    def test_billing_alias_needs_both_sources(self):
        name = "Town Hospital"
        args = (name, "County Health System", 1, False)
        alt = [(name, "01/01/2023")]
        self.assertEqual(billing(*args, alt, "Town Clinic"), "name mismatch")
        self.assertEqual(billing(*args, [], name), "name mismatch")
        self.assertIn("alternate", billing(*args, alt, name))
        self.assertEqual(billing(name, name, 2, True), "conflicting labels")
        self.assertEqual(billing(name, name + " Inc.", 1, True), "official EIN and NPI")

    def test_nj_roles_same_day_and_name(self):
        first = ("2026-12-23", "County Hosp", "GENERAL HOSPITAL")
        second = ("2026-12-23", "County Hospital", "ACUTE CARE HOSPITAL")
        roles = hospital_roles({first, second})
        self.assertEqual(len(roles), 1)
        self.assertEqual(next(iter(roles))[1], second[1])
        self.assertFalse(hospital_roles({first, ("2026-12-24", *second[1:])}))
        self.assertFalse(
            hospital_roles({first, (first[0], "County Medical", first[2])})
        )
        self.assertIsNone(
            identity(
                355, "different", "Town Hospital", "Town Hospital", "Town Hospital"
            )
        )

    def test_hospital_terms(self):
        prefix = "standard_charge|" + KEY + "|"
        record = {
            "code|1|type": "MS-DRG",
            "code|1": "001",
            "setting": "inpatient",
            "billing_class": "facility",
            prefix + "methodology": "case rate",
            prefix + "negotiated_percentage": "",
            prefix + "negotiated_dollar": "3421.55",
            prefix + "negotiated_algorithm": "",
            "count|" + KEY: "1 through 10",
            "additional_payer_notes|" + KEY: "",
        }
        self.assertEqual(screen(record, KEY), "case with utilization")
        held = {
            **record,
            "count|" + KEY: "0",
            "additional_payer_notes|" + KEY: NOT_USED,
        }
        self.assertEqual(screen(held, KEY), "zero use")
        for column, term in [
            ("code|2", "A"),
            ("modifiers", "01"),
            (prefix + "methodology", "per diem"),
            (prefix + "negotiated_algorithm", "Additional charges"),
            ("additional_generic_notes", "Conditional"),
            ("billing_class", "professional"),
            ("count|" + KEY, "0"),
            ("code|1", "000"),
            (prefix + "negotiated_percentage", "40"),
            (prefix + "negotiated_dollar", "0.00"),
        ]:
            self.assertNotEqual(
                screen({**record, column: term}, KEY), "case with utilization", column
            )

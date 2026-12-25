import json
import unittest

import duckdb

from scripts.discovery_horizon import links, resolve
from scripts.discovery_horizon_codes import codes
from scripts.discovery_horizon_omt2 import compare
from scripts.discovery_horizon_panels import groups


class TestHorizon(unittest.TestCase):
    def test_short_suffix_two_years(self):
        row = {"PLAN_ID": "91661NJ2340003"}
        self.assertEqual(resolve("NJ2340003", [[row, row], [row]]), row["PLAN_ID"])
        with self.assertRaises(ValueError):
            resolve("NJ2340003", [[row], [row, {"PLAN_ID": "12345NJ2340003"}]])
        with self.assertRaises(ValueError):
            resolve("1NJ2340003", [[row], []])

    def test_duplicate_structures(self):
        row = {
            "PLAN_ID": "91661NJ2340003",
            "MARKET": "Individual",
            "PLAN_NAME": "OMNIA Silver HSA",
        }
        plan = {
            "plan_id_type": "HIOS",
            "plan_id": "NJ2340003",
            "plan_market_type": "Individual",
            "issuer_name": "Horizon BCBSNJ",
            "plan_name": "OMNIA Silver Saver HSA",
        }
        groups = [{"reporting_plans": [plan]}] * 2
        proof = links(groups, {2026: [row], 2027: [row]})
        self.assertEqual(proof[row["PLAN_ID"]]["structures"], [0, 1])
        plan["plan_market_type"] = "Group"
        with self.assertRaises(ValueError):
            links(groups, {2026: [row], 2027: [row]})

    def test_issuer_grid(self):
        line = "OMNIA Silver Saver HSA   G4129   On Exchange - APTC"
        grid = codes([line])
        self.assertEqual(grid["G4129"]["title"], "OMNIA Silver Saver HSA")
        self.assertEqual(grid["G4129"]["subsidy"], "APTC")
        with self.assertRaises(ValueError):
            codes([line, line])

    def test_complete_groups_only(self):
        item = {
            "network_name": ["OMT2"],
            "provider_group_id": 7,
            "provider_groups": [{"npi": []}],
        }
        raw = json.dumps({"provider_references": [item, item]}).encode()[:-6]
        self.assertEqual(list(groups(raw, "OMT2")), [(7, {"npi": []})])
        with self.assertRaises(ValueError):
            list(groups(raw, "OMT1"))

    def test_omt2_exact_group_pos(self):
        with duckdb.connect(config={"threads": 1}) as db:
            q = db.execute
            q(
                """create table rates as select 1 rate_group_id,'99213' billing_code,'CPT' billing_code_type,'professional' billing_class,'negotiated' negotiated_type,'' modifiers,'02,11,22' service_codes, 12.34 negotiated_rate"""
            )
            q(
                "create table rate_providers as select 1 rate_group_id,10 provider_group_id"
            )
            q(
                """create table scoped as select 10 provider_group_id,'99213' code,1234 cents,'primary' role,'n' npi,'o' org,'34003' county"""
            )
            q(
                "insert into scoped select * replace(11 as provider_group_id) from scoped"
            )
            result = compare(db)
            self.assertEqual((result["eligible"], result["exact"]), (2, 1))

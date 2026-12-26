import json
import unittest
from io import BytesIO

import duckdb

from scripts.discovery_ok import eligible, triples
from scripts.discovery_ok_terms import collect, objects
from scripts.discovery_panels import membership, ok_grid, ut_tic


class TestPanelEvidence(unittest.TestCase):
    def test_explicit_directory(self):
        row = {
            "plan_id": "p",
            "plan_id_type": "HIOS-PLAN-ID",
            "network_tier": "PREFFERED",
            "years": [2027],
        }
        self.assertEqual(list(membership([row], {"A": {"p"}}, "PREFFERED")), ["A"])
        self.assertEqual(list(membership([row], {"A": {"p"}}, "PREFERRED")), [])
        self.assertEqual(
            list(membership([dict(row, years=[2026])], {"A": {"p"}}, "PREFFERED")), []
        )
        with self.assertRaises(ValueError):
            list(membership([row], {"A": {"p", "q"}}, "PREFFERED"))

    def test_tic_variant(self):
        pid = "42261UT0060001"
        panels = {"A": {"plans": {pid: {}}}}
        plans = [
            {
                "plan_id_type": "HIOS",
                "plan_id": pid + suffix,
                "plan_market_type": market,
            }
            for suffix, market in (("00", "individual"), ("01", "group"))
        ]
        groups = [{"reporting_plans": plans, "in_network_files": [{"location": "x"}]}]
        variants = {pid + "00", pid + "01"}
        self.assertEqual(
            ut_tic(panels, variants, groups), {"individual": 1, "group": 1}
        )
        plans[1]["plan_market_type"] = "individual"
        with self.assertRaises(ValueError):
            ut_tic(panels, variants, groups)

    def test_network_name(self):
        pid = "98905OK0130041"
        card = f'<section data-network="Select Plus"><div data-hios="{pid}-00"><span data-plan="2027{pid}-00" data-planyear="2027" data-pname="Gold">'
        plans = {
            "A": {"directory_name": "Select Plus", "plans": {pid: {"name": "Gold"}}}
        }
        self.assertEqual(ok_grid(plans, card), [])
        with self.assertRaises(ValueError):
            ok_grid(plans, card.replace("Select Plus", "DPC"))

    def test_typed(self):
        tin = {"type": "ein", "value": "000000000"}
        refs = [
            {
                "network_name": ["CommunityCare Network"],
                "provider_group_id": 1,
                "provider_groups": [{"npi": [1000000000], "tin": tin}],
            }
        ]
        self.assertEqual(triples(refs), {(1, "000000000", "1000000000")})
        tin["type"] = "npi"
        with self.assertRaises(ValueError):
            triples(refs)

    def test_rate_conflict(self):
        with duckdb.connect(config={"threads": 1}) as db:
            q = db.execute
            q(
                "create table providers as select 1 provider_group_id,'000000000' tin,'1000000000' npi"
            )
            q(
                "create table rate_providers as select 1 provider_group_id,1 rate_group_id"
            )
            q(
                """create table rates as select 1 rate_group_id,'99213' billing_code,'CPT' billing_code_type,'professional' billing_class,'fee schedule' negotiated_type, '' as modifiers, '' as service_codes, 50.0 negotiated_rate"""
            )
            eligible(db)
            self.assertEqual(q("select cents from terms").fetchall(), [(5000,)])
            q("drop table terms")
            q("insert into rates select * replace(60.0 as negotiated_rate) from rates")
            eligible(db)
            self.assertEqual(q("select * from terms").fetchall(), [])

    def test_stream_all_items(self):
        rate = {
            "billing_code": "99213",
            "billing_code_type": "CPT",
            "billing_code_type_version": "2026",
            "negotiation_arrangement": "ffs",
            "negotiated_rates": [
                {
                    "provider_references": [1],
                    "negotiated_prices": [
                        {
                            "billing_class": "professional",
                            "negotiated_type": "fee schedule",
                            "negotiated_rate": 12.34,
                            "setting": "outpatient",
                            "expiration_date": "2027-12-31",
                        }
                    ],
                }
            ],
        }
        ref = {
            "network_name": ["CommunityCare Network"],
            "provider_group_id": 1,
            "provider_groups": [
                {"npi": [1000000000], "tin": {"type": "ein", "value": "000000000"}}
            ],
        }
        src = json.dumps(
            {
                "provider_references": [ref],
                "in_network": [{"billing_code_type": "APC"}, rate, rate],
                "version": "2",
            }
        ).encode()
        stats = {"bytes": len(src)}
        values, report = collect(objects(BytesIO(src), stats))
        self.assertEqual(values, {(1, "99213", 1234): 2})
        self.assertEqual(stats["classes"], {"CPT": 2, "APC": 1})
        self.assertEqual(report["objects_by_code"], {"99213": 2})
        self.assertEqual(report["signatures"][0]["expires"], "2027-12-31")

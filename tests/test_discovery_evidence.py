"""Small, offline negative controls on state-specific evidence joins."""

import unittest
from decimal import Decimal
from unittest.mock import patch

import duckdb

from scripts.discovery_amerihealth import MRF, index_route, plan_keys, summarize
from scripts.discovery_mmo_facility import admitted, street
from scripts.discovery_nj import ADV, HOSP, tiers
from scripts.discovery_nv import LINKS, contracts, match


class EvidenceTests(unittest.TestCase):
    def test_market_not_inferred_from_product(self):
        p = {
            "plan_id": "91762NJ007",
            "plan_id_type": "hios",
            "plan_market_type": "individual",
        }
        r = {"reporting_plans": [p], "in_network_files": [{"location": MRF}]}
        index_route({"reporting_structure": [r]})
        with self.assertRaises(ValueError):
            index_route({"reporting_structure": [r, r]})
        p["plan_market_type"] = "group"
        with self.assertRaises(ValueError):
            index_route({"reporting_structure": [r]})

    def test_directory_year_and_explicit_tier(self):
        one = {
            "plan_id": "P",
            "plan_id_type": "HIOS-PLAN-ID",
            "years": [2026, 2027],
            "network_tier": "IN-NETWORK",
        }
        self.assertEqual(plan_keys({"plans": [one]}, {"P"}), {"P"})
        for change in (
            {"years": [2026]},
            {"network_tier": "PREFERRED"},
            {"plan_id": "Q"},
        ):
            self.assertFalse(plan_keys({"plans": [one | change]}, {"P"}))
        self.assertEqual(
            tiers("IHC Silver EPO AmeriHealth Hospital Advantage $50/$75"), HOSP
        )
        self.assertEqual(tiers("IHC Bronze EPO HSA AmeriHealth Advantage $25/$50"), ADV)
        self.assertFalse(tiers("IHC Bronze EPO Local Value $50/$75"))

    def test_scope_and_collisions(self):
        with duckdb.connect(config={"threads": 1}) as db:
            q = db.execute
            q("""create table rates as select 1 rate_group_id,'99213' billing_code,'CPT' billing_code_type,
                'professional' billing_class,123.45 negotiated_rate,'ffs' negotiation_arrangement,
                'negotiated' negotiated_type,'' modifiers,'9999-12-31' expiration_date,
                'both' setting,'11' service_codes""")
            q(
                "create table rate_providers as select 1 rate_group_id,2 provider_group_id"
            )
            q("""create table supported as select 'P' plan,'34001' county,'X' panel,'207Q00000X' tax,
                 '' ccn,2 provider_group_id,'Bill' business,'N' npi,'org' tin""")
            self.assertEqual(summarize(db)[0]["billing_ids"], 1)
            q("drop table eligible")
            q("drop table leads")
            q("drop table permitted")
            q(
                "insert into rates select * replace (2 as rate_group_id,190.45 as negotiated_rate) from rates"
            )
            q("insert into rate_providers values(2,2)")
            self.assertFalse(summarize(db))

    def test_facility_filters(self):
        self.assertEqual(street("123 South Park Avenue"), street("123 S PARK AVE."))
        self.assertNotEqual(street("123 South Park Avenue"), street("321 S PARK AVE"))
        p = {
            "negotiated_type": "negotiated",
            "setting": "both",
            "billing_class": "institutional",
            "negotiated_rate": Decimal("500.24"),
            "expiration_date": "9999-12-31",
        }
        self.assertTrue(admitted(p))
        for change in (
            {"setting": "outpatient"},
            {"negotiated_type": "per diem"},
            {"billing_code_modifier": ["26"]},
            {"service_code": ["11"]},
            {"negotiated_rate": Decimal("25.345")},
        ):
            self.assertFalse(admitted(p | change))

    def test_nevada_issuer_geography(self):
        def link(k, suffix):
            return f'<a href="https://api.centene.com/EOC/2027/45142NV{k}.pdf">Battle Born State Plan EOC{suffix} (PDF)</a>'

        html = link("013", "") + "".join(
            link(k, " - " + x[0]) for k, x in LINKS.items()
        )
        fips = {c for x in LINKS.values() for c in x[1]}
        self.assertEqual(contracts(html, fips)["32003"], "010")
        with self.assertRaises(ValueError):
            contracts(html.replace("Washoe", "Clark"), fips)
        row = {
            "issuer": "45142",
            "year": "2027",
            "network": "NVN002",
            "service_area": "NVS002",
            "hios_id": "45142NV0100001",
        }
        p = row | {
            "published": "Yes",
            "exchange": "Both",
            "name": "Sample",
            "metal": "Bronze",
        }
        offer = row | {
            "county": "32003",
            "rating_area": "1",
            "partial": "0",
            "zips": "",
        }
        plan = {
            "name": "Sample",
            "metal": "Bronze",
            "id": "45142NV0130001",
            "rates": {"1": [50]},
        }
        with patch("scripts.discovery_nv.AGES", ["21"]):
            args = (p, offer, plan, {(p["hios_id"], "1", "21"): 50})
            self.assertEqual(match(*args, {"32003": "010"})["release_id"], plan["id"])
            with self.assertRaises(ValueError):
                match(*args, {"32003": "011"})

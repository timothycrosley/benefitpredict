"""Synthetic tests for targeted Georgia and Kentucky billing proof."""

import unittest

import duckdb

from scripts.discovery_centene_targets import CONFIG, panel_sites, unique_rows


class TestTargets(unittest.TestCase):
    def test_location_membership(self):
        a = {"state": "GA", "postal": "12345", "plan_set": "a"}
        p = {"state": "GA", "target_counties": ["13001", "13003"], "plans": {"A", "B"}}
        z = {"12345": {"13001", "13003", "13005"}}
        self.assertEqual(
            panel_sites(a, {"a": {"A", "B", "C"}}, p, z), ["13001", "13003"]
        )
        self.assertFalse(panel_sites(a, {"a": {"C"}}, p, z))
        self.assertFalse(panel_sites(a, {"a": {"A", "B"}}, p, {}))
        with self.assertRaises(ValueError):
            panel_sites(a, {"a": {"A"}}, p, z)

    def test_other_billing_group(self):
        t = {
            "rate_group_id": 1,
            "billing_code": "99213",
            "service_codes": "11",
            "setting": "outpatient",
            "negotiated_type": "negotiated",
            "negotiation_arrangement": "ffs",
            "expiration_date": "12/31/9999",
            "multiplicity": 1,
            "modifiers": "",
            "negotiated_rate": 70,
        }
        with duckdb.connect(config=CONFIG) as db:
            db.execute("create table bills as select '123456789' bill,1 billing_key")
            db.execute(
                """create table scoped as select 1 provider_group_id,'123456789' bill,'ein' tin_type,'Billing Group' business,'person' person"""
            )
            cases = {1: [t], 2: [dict(t, rate_group_id=2, service_codes="11,22")]}
            (link,) = unique_rows(db, cases)["person"]
            self.assertEqual(link["billing_key"], 1)
            self.assertNotIn("tin", link)
            db.execute(
                "insert into scoped values(2,'123456789','ein','Billing Group',NULL)"
            )
            self.assertFalse(unique_rows(db, cases))
            db.execute("update scoped set person='person' where provider_group_id=2")
            self.assertFalse(unique_rows(db, cases))

    def test_confirmed_secondary_is_never_primary(self):
        from scripts.discovery_centene_targets_dac import review

        site = {
            "npi": "1",
            "state": "KY",
            "city": "Albany",
            "postal": "40000",
            "street": "1 First St",
            "suite": "Ste 1",
            "targets": {"KYN001": ["21111"]},
            "registry_city_zip": False,
            "taxonomy": ["207Q00000X"],
            "accepting": "accepting",
        }
        row = dict(
            site,
            street="1 FIRST STREET",
            suite="SUITE 1",
            business="Group Inc",
            specialty="FAMILY PRACTICE",
            pac="A",
            address_id="B",
            suppressed_suite="",
        )
        data = {"sites": [site], "panels": {"KYN001": {"target_counties": ["21111"]}}}
        term = {
            "business_name": "Group, Inc.",
            "billing_key": 5,
            "billing_code": "99213",
            "service_codes": "11",
        }
        terms = {
            "links": {"KYN001": [{"site_index": 0, "term": term, "role": "primary"}]}
        }
        dac = {"rows": {"centene": [row]}}
        zips = {"40000": {"21111", "21666"}}
        result = review(data, terms, dac, zips)
        self.assertFalse(result["primary"])
        self.assertEqual(result["secondary"][0]["zcta_counties"], ["21111", "21666"])
        row["suite"] = "STE 2"
        self.assertFalse(review(data, terms, dac, zips)["secondary"])

    def test_partial_county_and_tiers(self):
        from scripts.discovery_centene_targets_scope import ga_details

        plan = {
            "StandardComponentId": "12345GA0010001",
            "PlanId": "12345GA0010001-01",
            "HIOSProductId": "12345GA001",
            "MultipleInNetworkTiers": "No",
            "FirstTierUtilization": "100%",
            "SecondTierUtilization": "",
            "ServiceAreaId": "A",
        }
        areas = {("A", "13001"): {"PartialCounty": "Yes", "ZipCodes": "30123"}}
        with self.assertRaisesRegex(ValueError, "Partial county"):
            ga_details(plan, ["13001"], areas)
        with self.assertRaisesRegex(ValueError, "tier"):
            ga_details(dict(plan, MultipleInNetworkTiers="Yes"), ["13001"], areas)

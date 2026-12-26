"""Synthetic gates for the private Cedar County review."""

import unittest

import duckdb

from scripts import marketplace_mo_ed as ed


class TestEmergency(unittest.TestCase):
    def test_billing(self):
        with duckdb.connect(config={"threads": 1, "temp_directory": ""}) as db:
            db.execute(
                """create table practitioners as
                select 2383 provider_group_id,alias billing_key, 'ein' tin_type, true as valid,
                case when alias=158 then ? else 'other' end business_name,
                case when alias=158 then ? else null end as npi
                from unnest([41,56,60,88,104,158,167]) t(alias)""",
                [ed.ORG, ed.PERSON],
            )
            db.execute(
                "create table links as select 2383 provider_group_id,17654 rate_group_id"
            )
            db.execute("""create table terms as select 17654 rate_group_id, '99283' billing_code,
              'professional' billing_class, 'CPT' billing_code_type, 'outpatient' setting,
              '23' service_codes, 'ffs' negotiation_arrangement,'negotiated' negotiated_type,
              68.01::double negotiated_rate,'12/31/9999' expiration_date,'' modifiers""")
            ed.check_rates(db)
            db.execute(
                "insert into practitioners values(40,162,'ein',true,'different',?)",
                [ed.PERSON],
            )
            db.execute("insert into links values(40,555)")
            db.execute(
                "insert into terms select * replace(555 as rate_group_id, '25' as modifiers) from terms"
            )
            ed.check_rates(db)
            db.execute(
                "update terms set modifiers='',service_codes='' where rate_group_id=555"
            )
            with self.assertRaisesRegex(ValueError, "Competing"):
                ed.check_rates(db)
            db.execute("delete from practitioners where billing_key=167")
            with self.assertRaisesRegex(ValueError, "aliases"):
                ed.check_rates(db)

    def test_filing(self):
        pid = "99723MO0110010"
        name = "Complete Gold + Vision + Adult Dental"
        links = [{"files": [ed.url("MO")]}]
        grid = [
            {
                "State": "MO",
                "HiosID": pid + "-01",
                "BGCSRVariance": "Standard Cost Share",
                "PlanMktgName1": "Complete Gold",
                "PlanMktgName2": "",
            }
        ]
        filing = {
            "filing": name,
            "submission": ed.FILING,
            "decision": "product and title only",
            "title": name,
            "product": pid[:10],
            "peers": [pid],
            "links": links,
        }
        roster = [
            {
                "plan_id": pid,
                "marketing_name": name,
                "plan_id_type": "HIOS-PLAN-ID",
                "network": [{"network_tier": "PREFERRED"}],
            }
        ]

        def check():
            return ed.title_check(pid, name, filing, roster, grid, links)

        self.assertIsNone(check())
        filing["filing"] = "Complete Gold"
        self.assertIn("filing", check())
        filing["filing"] = name
        roster.append(roster[0])
        self.assertIn("ambiguity", check())
        roster.pop()
        grid[0]["HiosID"] = pid + "-00"
        self.assertIn("variant", check())

    def test_site(self):
        common = {
            "state": "MO",
            "county": ed.COUNTY,
            "postal": "64744",
            "ccn": ed.CCN,
            "year": 2027,
            "tier": "PREFERRED",
            "as_of": "2026-12-11",
            "cms_street": "1401 SOUTH PARK STREET",
            "street": "1401 S PARK ST",
            "city": "EL DORADO SPRINGS",
            "suite": "",
            "plans": ["test"],
        }
        hospital = {
            **common,
            "roles": ["HOSPITAL"],
            "npi": ed.HOSPITAL,
            "business": ed.ORG,
            "kind": "FACILITY",
            "part": 1,
            "row": 1,
        }
        person = {
            **common,
            "npi": ed.PERSON,
            "accepting": "accepting",
            "registry_city_postal": True,
            "registry_county": None,
            "shard": "test",
        }
        dac = {
            **common,
            "npi": ed.PERSON,
            "business": ed.ORG.upper(),
            "pac": "7315841129",
            "address_id": "MO647442037EL1401XSTXX400",
            "specialty": "EMERGENCY MEDICINE",
            "suppressed_suite": "",
        }
        cms = {
            "Facility ID": ed.CCN,
            "Facility Name": ed.ORG.upper(),
            "Address": common["cms_street"],
            "City/Town": common["city"],
            "State": "MO",
            "ZIP Code": "64744",
            "County/Parish": "CEDAR",
            "Emergency Services": "Yes",
        }

        def check():
            return ed.sites(
                {"clinicians": [person], "hospitals": [hospital]},
                [dac],
                [(ed.PERSON, "MO", "64744", common["city"], "207R00000X 207P00000X")],
                [cms],
                ["test"],
            )

        self.assertEqual(check()["npi"], ed.PERSON)
        for row, key, value in [
            (hospital, "suite", "2"),
            (person, "street", "Elsewhere"),
            (person, "tier", "OTHER"),
            (hospital, "plans", []),
            (dac, "specialty", "OTHER"),
            (dac, "business", "OTHER"),
            (cms, "Emergency Services", "No"),
        ]:
            old = row[key]
            row[key] = value
            with self.assertRaises(ValueError):
                check()
            row[key] = old

    def test_terms(self):
        price = {
            "billing_class": "professional",
            "expiration_date": "12/31/9999",
            "negotiated_rate": "68.01",
            "negotiated_type": "negotiated",
            "service_code": ["23"],
            "setting": "outpatient",
        }
        term = {
            "item": 4366,
            "rate": 127,
            "arrangement": "ffs",
            "conditions": [False],
            "prices": [price],
            "price_fields": [sorted(price)],
            "rate_fields": ["negotiated_prices", "provider_references"],
            "item_fields": [
                "billing_code",
                "billing_code_type",
                "billing_code_type_version",
                "description",
                "name",
                "negotiated_rates",
                "negotiation_arrangement",
            ],
        }
        proof = {"group": 2383, "single_bill": True, "labels": ed.LABELS, "raw": [term]}
        data = {
            "target": [2383, 17654, "99283", "23", "CPT"],
            "sha256": ed.SHA,
            "url": ed.url("MO"),
            "header": {
                "last_updated_on": ed.UPDATED,
                "reporting_entity_name": ed.ENTITY,
            },
            "term_checks": {"2383": True},
            "proof": {"2383": proof},
        }
        ed.raw_check(data)
        for row, key, value in [
            (term, "conditions", [True]),
            (price, "service_code", ["23", "11"]),
            (price, "billing_class", "institutional"),
            (proof, "single_bill", False),
        ]:
            old = row[key]
            row[key] = value
            with self.assertRaises(ValueError):
                ed.raw_check(data)
            row[key] = old

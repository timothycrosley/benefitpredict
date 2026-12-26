import io
import json
import unittest
from collections import Counter

import duckdb

from scripts.discovery_ga import networks_for, plan_groups, references
from scripts.discovery_ga_leads import exact_title, terms, typed


class TestGeorgia(unittest.TestCase):
    pid = "70893GA0070013"

    def test_plan_year_and_plan_sets(self):
        row = {
            "plan_id": self.pid,
            "plan_id_type": "HIOS-PLAN-ID",
            "network": [{"network_tier": "PREFERRED"}],
            "marketing_name": "Plus SELECT Silver",
            "years": [2027],
        }
        expected = {"Plus SELECT": {self.pid}}
        self.assertEqual(
            plan_groups(
                [row, row | {"years": [2026]}], {self.pid: "Plus SELECT Silver"}
            ),
            expected,
        )
        groups = expected | {"Premier": {"p1", "p2"}}
        self.assertEqual(networks_for({self.pid}, groups), ["Plus SELECT"])
        with self.assertRaises(ValueError):
            networks_for({self.pid, "p1"}, groups)

    def test_group_intersection(self):
        doc = {
            "provider_references": [
                {
                    "provider_group_id": 1,
                    "network_name": ["a", "b"],
                    "provider_groups": [{"npi": [1, 2, 2]}],
                },
                {
                    "provider_group_id": 2,
                    "network_name": ["b"],
                    "provider_groups": [{"npi": [3]}],
                },
            ],
            "in_network": [],
        }
        result = references(
            io.BytesIO(json.dumps(doc).encode()), {"a": {1}, "b": {1, 3}}
        )
        self.assertTrue(result["references_complete"])
        self.assertEqual(result["labels"]["b"]["groups_with_ga_directory_npis"], [1, 2])
        self.assertEqual(result["labels"]["a"]["ga_directory_npis"], 1)
        self.assertEqual(
            result["labels"]["b"]["distinct_npis_by_directory_product"],
            {"a": 1, "b": 2},
        )

    def test_ein_requires_same_group_tax_id_and_clinician(self):
        doc = {
            "provider_references": [
                {
                    "provider_group_id": 3,
                    "provider_groups": [
                        {"npi": [1, 2], "tin": {"type": "ein", "value": "00-0000001"}},
                        {"npi": [3], "tin": {"type": "npi", "value": "00-0000001"}},
                        {"npi": [4], "tin": {"type": "ein", "value": "00-0000002"}},
                    ],
                }
            ]
        }
        wanted = {(3, "00-0000001", npi) for npi in range(1, 5)} | {
            (4, "00-0000001", 1)
        }
        result = typed(io.BytesIO(json.dumps(doc).encode()), wanted)
        self.assertEqual(result["expected_triples"], 5)
        self.assertEqual(result["typed_exact_triples"], 2)

    def test_exact_title_must_be_unique(self):
        c = Counter({(self.pid[:10], "Ambetter GA Plus SELECT"): 1})
        self.assertEqual(
            exact_title(self.pid, "Plus SELECT 1", "Plus SELECT", c)[0], "grid"
        )
        c[self.pid[:10], "Ambetter GA Plus SELECT 1"] += 1
        with self.assertRaises(ValueError):
            exact_title(self.pid, "Plus SELECT 1", "Plus SELECT", c)

    def test_rate_filter(self):
        with duckdb.connect(config={"threads": 1}) as db:
            db.execute("""create table rates as select i rate_group_id,'99213' billing_code, 'CPT' billing_code_type,'professional' billing_class,
                if(i=1,'inpatient','outpatient') as setting,if(i=2,'22','11') service_codes,if(i=3,'25','') modifiers,
                'ffs' negotiation_arrangement,'negotiated' negotiated_type,if(i=4,1.002,112.20)::double negotiated_rate,
                if(i=5,'12/31/2026','12/31/9999') expiration_date from range(7) t(i)""")
            db.execute("insert into rates select * from rates where rate_group_id=6")
            terms(db)
            self.assertEqual(
                db.execute("select * from eligible").fetchall(), [(0, "99213", 11220)]
            )

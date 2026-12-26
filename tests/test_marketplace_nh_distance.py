import unittest

import duckdb

from scripts.marketplace_nh_distance import assemble, verify_units


class NewHampshire(unittest.TestCase):
    def test_components_and_leading_zero(self):
        points = {"33011": {"03101": [42.99, -71.46], "03102": [43.01, -71.49]}}
        plan = "96751NH0150015"
        u = ("33011", plan, "31231", "03102", "facility negotiated")
        v = ("33011", plan, "96136", "03101", "professional fee schedule")
        data, counts, kinds = assemble([u, v, u], points)
        self.assertEqual(counts["units"], 2)
        self.assertEqual(data["33011"]["plans"][plan]["31231"], ["03102"])
        self.assertEqual(
            data["33011"]["components"][plan]["31231"], "facility negotiated"
        )
        self.assertIsNone(data["33011"]["origins"]["03102"]["03102"])
        self.assertEqual(kinds["professional fee schedule"], 1)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            assemble([u, (*u[:-1], "professional fee schedule")], points)
        with self.assertRaisesRegex(ValueError, "Unknown"):
            assemble([(*u[:3], "03103", u[-1])], points)

    def test_verified_unit_scope(self):
        with duckdb.connect(config={"threads": 1, "temp_directory": ""}) as db:
            db.execute("""create table p as select 'NH' as state, '33011' county, '96751NH0150015' plan_id,
            'network' network,'31231' code,'institutional' billing_class,'negotiated' basis,'hash' source_sha,
            date '2026-12-01' snapshot,date '2026-12-17' directory_date,2027 as year,'plan' disclosure_level""")
            db.execute("""create table verified_unit as select state,county,plan_id as plan,network,code,
            billing_class,basis,source_sha as sha,1 price_links,snapshot::varchar as snapshot,
            directory_date::varchar as directory_date from p""")
            verify_units(db, db)
            db.execute("update verified_unit set billing_class='professional'")
            with self.assertRaisesRegex(ValueError, "ledger"):
                verify_units(db, db)

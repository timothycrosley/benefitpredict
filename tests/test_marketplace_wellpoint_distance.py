import unittest
from unittest.mock import patch

import duckdb

from scripts import marketplace_wellpoint_distance as w


class Wellpoint(unittest.TestCase):
    def test_identity_and_rejections(self):
        with duckdb.connect(config={"threads": 1, "temp_directory": ""}) as db:
            db.execute(
                """create table support as select 'f' as file,'47501TX0030001' plan_id,'a' npi,
            date '2026-12-17' last_updated_on,'PARTICIPATING' tier,1 provider_id,'b' billing_npi,
            '48029' county,17 provider_group_id,'nCLINIC' org,'N' network,'99213' code,'primary' role,
            '' modifier,100 cents,'fee schedule' basis,date '2026-12-01' snapshot,? source_sha""",
                [w.PINS["TX"][0]],
            )
            db.execute(
                "create table people as select '48029' county,1 provider_id,'Clinic' provider,'TOWN' city"
            )
            db.execute(
                "create table roster as select '48029' county,1 provider_id,['b'] billing_npis,['a'] roster_npis"
            )
            db.execute("""create table registry as select * from (values
            ('a','1','48029','70000','TOWN',''),('b','2','48029','70000','TOWN','CLINIC'))
            x(npi,kind,county,postal,city,organization)""")
            db.execute("""create table participation as select s.*,'TX' state_code,2027 as year,'professional' billing_class,
              'outpatient' setting,'plan' disclosure_level,last_updated_on directory_date,provider,city
              from support s join people using(county,provider_id)""")
            db.execute("alter table participation rename state_code to state")
            db.execute("create table rejected as from participation limit 0")
            w.identities(db)
            self.assertEqual(
                db.execute("select usable from locations").fetchone(), (True,)
            )
            with patch.dict(w.SCOPE, {"TX": ("47501", 1, 1, 1, 1, 0)}):
                self.assertEqual(
                    w.screen(db, "TX", {"plans": ["47501TX0030001"]}), (1, 1)
                )
            db.execute("drop table direct")
            db.execute("insert into rejected from participation")
            with (
                patch.dict(w.SCOPE, {"TX": ("47501", 1, 1, 1, 1, 1)}),
                self.assertRaisesRegex(ValueError, "Rejected"),
            ):
                w.screen(db, "TX", {"plans": ["47501TX0030001"]})
            db.execute("drop table locations")
            db.execute("update roster set billing_npis=['b','c']")
            w.identities(db)
            self.assertEqual(
                db.execute("select usable from locations").fetchone(), (False,)
            )
            db.execute("drop table locations")
            db.execute("update roster set billing_npis=['b']")
            db.execute("update registry set postal='70001' where npi='b'")
            w.identities(db)
            self.assertEqual(
                db.execute("select usable from locations").fetchone(), (False,)
            )

            db.execute("drop table locations")
            db.execute("update registry set postal='70000'")
            db.execute(
                "insert into people select * replace (2 as provider_id) from people"
            )
            db.execute(
                "insert into support select * replace (2 as provider_id) from support"
            )
            db.execute(
                "insert into roster select * replace (2 as provider_id) from roster"
            )
            w.identities(db)
            self.assertEqual(
                db.execute("select usable from locations").fetchall(), [(False,)]
            )

    def test_zip_sets(self):
        data = {
            "bindings": {"48029": {"p": {"99213": 0, "99214": 1}}},
            "sets": [["78201"], ["78201", "78202"]],
        }
        points = {"48029": {"78201": [29.5, -98.5], "78202": [29.6, -98.5]}}
        counties, counts = w.assemble(data, points)
        self.assertEqual(counties["48029"]["plans"]["p"]["99213"], ["78201"])
        self.assertEqual(
            counties["48029"]["origins"]["78202"], {"78201": 6.9, "78202": None}
        )
        self.assertEqual(counts["unit_destinations"], 3)
        del points["48029"]["78201"]
        with self.assertRaisesRegex(ValueError, "Missing destination"):
            w.assemble(data, points)

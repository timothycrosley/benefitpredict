import io
import unittest

import duckdb

from scripts import marketplace_bcbstx_distance as tx


class TexasZipTests(unittest.TestCase):
    def test_practice_single_site_before_state_filter(self):
        header = "NPI,Facility Name,org_pac_id,adr_ln_1,adr_ln_2,ln_2_sprs,City/Town,State,ZIP Code,adrs_id\n"
        row = "1,Clinic LLC,p,11 Main,Ste A,,Dallas,TX,75201,id\n"
        self.assertEqual(
            tx.collect(io.StringIO(header + row + row), {"1"}),
            [("1", "CLINICLLC", "75201", "DALLAS", "11 MAIN STE A")],
        )
        for alt in [
            row.replace("TX", "OK"),
            row.replace("Ste A", "Ste B"),
            row.replace(",,", ",Y,"),
        ]:
            self.assertFalse(tx.collect(io.StringIO(header + row + alt), {"1"}))

    def test_conflict_precedes_address_filter(self):
        with duckdb.connect(config={"threads": 1}) as db:
            db.execute("""create table witnesses as select '48001' county,'Clinic' provider,'Dallas' city,
              1 provider_id,'t123456789' org,'99213' code,'office' as role,'123' npi,'A' shard,'2026-12-07' as_of,100 cents""")
            db.execute("""create table locations as select '123' npi,'A' shard,'2026-12-07' as_of,'DALLAS' city,
              'CLINIC' practice,'75201' postal,'11 MAIN' address""")
            tx.clean(db)
            self.assertEqual(
                db.execute("select postal from clean").fetchall(), [("75201",)]
            )
            db.execute(
                "insert into witnesses select * replace('B' as shard,101 as cents) from witnesses"
            )
            tx.clean(db)
            self.assertFalse(db.execute("from clean").fetchall())

    def test_panel_ambiguity(self):
        with duckdb.connect(config={"threads": 1}) as db:
            db.execute("""create table directory as select 'BAV' panel,'INDIVIDUAL' kind,'1' npi,'DALLAS' city,
              '75201' postal,'11 MAIN STE A' address,'A' shard,'2026-12-07' as_of""")
            db.execute(
                "create table dac as select npi,city,postal,address,'CLINIC' practice from directory"
            )
            tx.locate(db, "BAV")
            self.assertEqual(len(db.execute("from locations").fetchall()), 1)
            db.execute(
                "insert into directory select * replace('11 MAIN STE B' as address) from directory"
            )
            tx.locate(db, "BAV")
            self.assertFalse(db.execute("from locations").fetchall())

    def test_disjoint_panels_and_distinct_destinations(self):
        def example(plan, z):
            return {
                "method": "test",
                "counts": {"units": 1},
                "counties": {
                    "48001": {
                        "plans": {plan: {"99213": [z]}},
                        "origins": {
                            "75100": {"75100": None, "75101": 1.2},
                            "75101": {"75101": None, "75100": 1.2},
                        },
                    }
                },
            }

        first = example("A", "75100")
        second = example("B", "75101")
        result = tx.combine({"Wellpoint": first, "BAV": second})
        self.assertEqual(result["plan_sources"], {"A": "Wellpoint", "B": "BAV"})
        self.assertEqual(result["counties"]["48001"]["plans"]["A"]["99213"], ["75100"])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            tx.combine({"Wellpoint": first, "BAV": first})
        second["counties"]["48001"]["origins"]["75100"]["75101"] = 2
        with self.assertRaisesRegex(ValueError, "reference conflict"):
            tx.combine({"Wellpoint": first, "BAV": second})

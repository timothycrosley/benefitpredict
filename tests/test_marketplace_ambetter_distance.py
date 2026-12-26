import io
import unittest

import duckdb

from scripts import marketplace_ambetter_distance as amb


class AmbetterZipTests(unittest.TestCase):
    def test_address_unambiguous_across_states(self):
        header = "NPI,Facility Name,org_pac_id,adr_ln_1,adr_ln_2,ln_2_sprs,City/Town,State,ZIP Code,adrs_id\n"
        row = "3,Clinic LLC,p,11 Main,Ste A,,Houston,TX,77001,id\n"

        def check(rows):
            return amb.collect(io.StringIO(header + rows), {"3": {"TX"}})

        self.assertEqual(
            check(row + row),
            [("3", "CLINICLLC", "TX", "77001", "HOUSTON", "11 MAIN", "STE A")],
        )
        self.assertFalse(check(row + row.replace("TX", "OK")))
        self.assertFalse(check(row.replace(",,", ",Y,")))
        self.assertFalse(check(row + row.replace("Ste A", "Ste B")))

    def test_ambiguous_bill_and_unlocated_competitor(self):
        with duckdb.connect(config=amb.CONFIG) as db:
            db.execute("""create table witnesses as select 'TX' state,'48001' county,'77001' postal,
              'Clinic' provider,'HOUSTON' city,'P1' plan_id,1 provider_id,'t123456789' org,
              '99213' code,'pcp' as role,'123' npi,'A' shard,'2026-12-11' as_of,100 cents""")
            db.execute(
                """create table locations as select state,postal,city,plan_id,npi,shard,as_of,'CLINIC' practice from witnesses"""
            )
            amb.match(db)
            self.assertEqual(
                db.execute("select postal from resolved").fetchall(), [("77001",)]
            )
            for expr in ("101 as cents", "'t987654321' as org", "'456' as npi"):
                db.execute(
                    "insert into witnesses select * replace('B' as shard,"
                    + expr
                    + ") from witnesses"
                )
                amb.match(db)
                self.assertFalse(db.execute("from resolved").fetchall())
                db.execute("delete from witnesses where shard='B'")

    def test_indiana_merge_disjoint_service_lookup(self):
        c = "18003"
        code = "95115"
        pid = "35065IN0040001"
        other = "17575IN0000001"
        p = {"18003": {"46704": [41.1, -85.2], "46815": [41.2, -85.0]}}
        tag = "Ambetter-IN"
        extra = amb.payload("IN", [(c, pid, code, "46815", tag)], {tag: {}}, p)
        base = {
            "source_sha": "s",
            "snapshot": "old",
            "directory_date": "d",
            "scope": "fee",
            "evidence_sha256": "e",
            "counts": {"units": 1},
            "counties": {
                c: {
                    "plans": {other: [code]},
                    "destination": "46704",
                    "origins": {"46704": None, "46815": 12.0},
                }
            },
        }
        merged = amb.merge_state("IN", base, extra)
        area = merged["counties"][c]
        self.assertEqual(area["plans"][pid][code], ["46815"])
        self.assertEqual(area["plans"][other][code], ["46704"])
        self.assertEqual(area["panel_by_plan"], {pid: tag, other: "Indiana"})
        self.assertEqual(area["origins"]["46815"]["46704"], 12.0)
        self.assertIsNone(area["origins"]["46815"]["46815"])
        self.assertEqual(merged["counts"]["units"], 2)
        with self.assertRaisesRegex(ValueError, "plan overlap"):
            amb.merge_state(
                "IN",
                base,
                amb.payload("IN", [(c, other, code, "46815", tag)], {tag: {}}, p),
            )

    def test_reject_cross_panel_and_missing_points(self):
        c = "45001"
        row = (c, "79222SC0010038", "17000", "29639")
        p = {c: {"29620": [34, -82]}}
        with self.assertRaisesRegex(ValueError, "outside county"):
            amb.payload("SC", [(*row, "a")], {}, p)
        with self.assertRaisesRegex(ValueError, "Cross-panel"):
            amb.payload("SC", [(*row, "a"), (*row, "b")], {}, p)

import unittest

import duckdb

from scripts.discovery_ed_registry import CONFIG, summary


class TestRegistry(unittest.TestCase):
    def test_competing(self):
        with duckdb.connect(config=CONFIG) as db:
            db.execute("""create table candidates as select 'GA' as state, 'aa' as npi,'bb' as plan_id,'cc' as ccn,'foo' as city,'12345' as postal,'01001' as county;
            create table members as select 'bb' as plan_id,'set' as plan_set;
            create table addr as select 'GA' as state,'aa' as npi,'set' as plan_set,'foo' as city,'12345' as postal,'1 Main' as street,'' as suite,'today' as as_of,'accepting' as accepting;
            create table registry as select 'GA' as state,'aa' as npi,'1' as kind,'12345' as postal,'FOO' as city,'01001' as county,'other 207P00000X' as tax""")
            self.assertEqual(summary(db)["focused"], [("GA", 1, 1, 1, 1)])
            db.execute(
                "insert into addr select * replace ('2 Main' as street) from addr"
            )
            self.assertFalse(summary(db)["focused"])
            db.execute(
                "insert into candidates select * replace ('dd' as ccn) from candidates"
            )
            self.assertEqual(summary(db)["multi_ccn"], [("GA", 1, 2, 2, 1)])
            db.execute("insert into registry from registry")
            self.assertFalse(summary(db)["local_emergency"])

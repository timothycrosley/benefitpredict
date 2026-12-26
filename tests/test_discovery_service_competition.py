import unittest

import duckdb

from scripts.discovery_service_competition import competition


class Competition(unittest.TestCase):
    def test_distinct_billers(self):
        with duckdb.connect(config={"threads": 1}) as db:
            db.execute("""create table matched as select * from (values
                ('test','one',1,10,'primary'),('test','two',2,20,'other'),
                ('test','one',3,10,'primary')) s(npi,org,provider_group_id,negotiated_rate,role)""")
            scope = competition(db)
            self.assertEqual(scope["npi"]["multiple_amounts"], 1)
            self.assertEqual(scope["npi_biller"]["multiple_amounts"], 0)
            self.assertEqual(scope["npi_biller"]["multi_group"], 1)
            db.execute("insert into matched values ('test','one',4,20,'primary')")
            self.assertEqual(competition(db)["npi_biller"]["multiple_amounts"], 1)

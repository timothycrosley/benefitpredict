import unittest

import duckdb

from scripts.discovery_tx_extra import screen


class PeerReview(unittest.TestCase):
    def test_same_npi_other_biller_and_other_npi_same_biller(self):
        with duckdb.connect(config={"threads": 1}) as db:
            db.execute("""
            create table flags as select 'c' npi, '99212' code;
            create table t as select * from (values
            ('a','99213','b1',1,10,20),('a','99212','b1',1,11,55),
            ('b','99213','b2',3,12,55),('d','99212','b3',4,13,12))
            v(npi,code,bill,provider_group_id,rate_group_id,negotiated_rate);
            create table h as select * from (values
            ('a','b1',1),('a','b3',2),('b','b2',3),('d',NULL,4))
            v(npi,bill,provider_group_id);
            create table rr as select * from (values
            (1,'99213',10,20),(1,'99212',11,55),(2,'99213',10,20),
            (3,'99213',12,55),(4,'99212',13,12))
            v(provider_group_id,billing_code,rate_group_id,negotiated_rate);
            """)
            self.assertEqual(
                screen(db), {("a", "99213"), ("c", "99212"), ("d", "99212")}
            )

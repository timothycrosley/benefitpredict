"""Exercise competition across groups without a release or SSD access."""

import unittest

import duckdb

from scripts.marketplace_oscar_overlap import screen


class OscarOverlapTest(unittest.TestCase):
    def setUp(self):
        self.d = duckdb.connect(config={"threads": 1})
        self.addCleanup(self.d.close)
        self.d.execute("""
          create table providers as select 1 provider_group_id,'n' npi,'12-3456789' tin,'ein' tin_type;
          insert into providers values (2,'n','123456789','ein');
          create table rates as select 1 rate_group_id,'99213' billing_code,75 negotiated_rate,
            '11,13' service_codes,'professional' billing_class,'negotiated' negotiated_type,
            'ffs' negotiation_arrangement,'both' setting,'' modifiers,'CPT' billing_code_type,
            '2028-01-01' expiration_date;
          insert into rates select * replace(2 as rate_group_id,90 as negotiated_rate,
            '02,11' as service_codes) from rates;
          create table rate_providers as select provider_group_id,provider_group_id rate_group_id from providers;
          create table evidence as select 1 provider_group_id, 1 rate_group_id, 'n' npi,
            '99213' code,7500 cents,'11,13' service_codes,date '2028-01-01' expires;
        """)

    def test_multiple_groups_same_biller(self):
        self.assertEqual(screen(self.d), (1, 1))
        self.d.execute("update rate_providers set provider_group_id=1")
        self.assertEqual(screen(self.d), (1, 1))

    def test_disjoint_place_and_universal(self):
        self.d.execute("update rates set service_codes='22' where rate_group_id=2")
        self.assertEqual(screen(self.d), (1, 0))
        self.d.execute("update rates set service_codes='CSTM-00' where rate_group_id=2")
        self.assertEqual(screen(self.d), (1, 1))

    def test_unrelated_biller(self):
        self.d.execute("update providers set tin='123456780' where provider_group_id=2")
        self.assertEqual(screen(self.d), (1, 0))

    def test_missing_witness(self):
        self.d.execute("delete from providers where provider_group_id=1")
        self.assertEqual(screen(self.d), (1, 1))

    def test_duplicate_price_and_expired_term(self):
        self.d.execute("update rates set negotiated_rate=75")
        self.assertEqual(screen(self.d), (1, 0))
        self.d.execute(
            "update rates set negotiated_rate=88,expiration_date='2026-12-31' where rate_group_id=2"
        )
        self.assertEqual(screen(self.d), (1, 0))

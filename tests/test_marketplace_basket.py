import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts.marketplace_basket import basket, summarize
from scripts.marketplace_continuity import base_id


class BasketTests(unittest.TestCase):
    def test_domains_and_unique_units(self):
        rows = basket()
        self.assertEqual(len(rows), len({r[0] for r in rows}))
        self.assertGreaterEqual(len(rows), 200)
        self.assertTrue(
            {
                "pcp",
                "urgent",
                "specialist",
                "lab",
                "imaging",
                "mental",
                "pt",
                "maternity",
                "surgery",
                "inpatient",
            }
            <= {r[3] for r in rows}
        )

    def test_organization_counts_and_dates(self):
        with TemporaryDirectory(dir="build") as tmp, duckdb.connect() as db:
            q = db.execute
            q("""create table services(state varchar,supplement boolean,county varchar,network varchar,
               code varchar,organizations int,negotiated int,scoped boolean,oldest date,newest date,undated bigint)""")
            q("create table basket as select '99213' code")
            q(
                """copy (select '00001' county,'example' network,'99213' code,
                'provider scope unverified' as scope, 'primary' as role,*
                from (values (1,'negotiated','',date '2026-12-01'),
                    (1,'negotiated','',date '2026-12-02'),
                    (2,'negotiated','',null),
                    (3,'negotiated','25',date '2026-12-03'),
                    (4,'fee schedule','',date '2026-12-04'))
                t(provider_id,basis,modifier,snapshot)) to ? (format parquet)""",
                [str(Path(tmp) / "prices.parquet")],
            )
            summarize(db, "TX", Path(tmp), True)
            self.assertEqual(
                q("""select organizations,negotiated,scoped,undated,
                newest-oldest from services""").fetchall(),
                [(2, 2, False, 1, 3)],
            )


class ContinuingPlans(unittest.TestCase):
    def match(self, pid, market="Individual", kind="HIOS"):
        return base_id(
            {"plan_market_type": market, "plan_id_type": kind, "plan_id": pid}
        )

    def test_specific_id_and_market(self):
        self.assertEqual(self.match("40513CA0380003"), "40513CA0380003")
        for pid in ("40513CA038", "40513CA038000301", "40513CA0380003X"):
            self.assertIsNone(self.match(pid))
        self.assertIsNone(self.match("40513CA0380003", "group"))
        self.assertIsNone(self.match("40513CA0380003", kind="EIN"))

    def test_only_reviewed_variant(self):
        self.assertEqual(self.match("38128ID010000201"), "38128ID0100002")
        self.assertIsNone(self.match("38128ID010000202"))

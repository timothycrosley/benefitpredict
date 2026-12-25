"""Synthetic controls for three independent Trio fee schedules."""

import unittest

import duckdb

from scripts.discovery_california import PANELS, screen


def matching(values):
    with duckdb.connect(config={"threads": 1, "memory_limit": "48MB"}) as db:
        db.execute("create temp table basket as select '11111' as code")
        db.execute("""create temp table prices(code varchar,network varchar,county varchar,provider_id int,role varchar,basis varchar,
            cents int[], scope varchar,sources varchar[],modifier varchar)""")
        for (net, (_, h)), (provider, role, cents, scope) in zip(
            PANELS.items(), values, strict=True
        ):
            db.execute(
                "insert into prices values('11111',?,'06001',?,?,'negotiated',?,?,?,'')",
                [net, provider, role, cents, scope, [h]],
            )
        return screen(db)[1]


ROW = (1, "primary", [100], "single network")


class Trio(unittest.TestCase):
    def test_agree(self):
        result = matching([ROW, ROW, ROW])
        self.assertEqual(result["06001"]["11111"], {"negotiated": 1})

    def test_disagree(self):
        for bad in [
            (2, "primary", [100], "single network"),
            (1, "specialty", [100], "single network"),
            (1, "primary", [101], "single network"),
            (1, "primary", [100, 105], "single network"),
        ]:
            self.assertEqual(matching([ROW, bad, ROW]), {})

    def test_scope(self):
        with self.assertRaises(ValueError):
            matching([ROW, ROW, (1, "primary", [100], "unverified")])

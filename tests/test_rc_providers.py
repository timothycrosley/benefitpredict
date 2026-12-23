import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

from scripts import rc_providers as rc


class ProviderPrices(unittest.TestCase):
    def test_intersections_and_rank(self):
        # Network 1 appears in both disclosures. Never carry the other
        # network's cheaper rate across the intersection.
        masks = {1: 0b011, 2: 0b110}
        rows = [(1, 1, 10000, 3), (2, 0, 50000, 1)]
        self.assertEqual(rc.prices(rows, masks), {100: 1, 500: 6})
        rows = [(1, 0, 10000, 1), (2, 0, 50000, 1)]
        self.assertEqual(rc.prices(rows, masks), {100: 1, 300: 2, 500: 4})
        self.assertEqual(rc.prices(rows[::-1], masks), {100: 1, 300: 2, 500: 4})

    def test_sparse_matches_intersection_method(self):
        import random

        rng = random.Random(56)
        masks = {i: rng.getrandbits(15) or 1 for i in range(25)}
        for _ in range(30):
            rows = [
                (
                    rng.randrange(25),
                    rng.randrange(3),
                    rng.randrange(2000, 500000),
                    rng.randrange(1, 51),
                )
                for _ in range(42)
            ]
            self.assertEqual(rc.prices(rows, masks), rc.sparse_prices(rows, masks))

    def test_provider_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            folder = Path(tmp) / "test"
            work = folder / "work"
            work.mkdir(parents=True)
            tables = {
                "network_real": "select i network_id, ['test'] file_names, 'PPO' product from range(3) t(i)",
                "ns_net": "select * from (values (1,0),(1,1),(2,1),(2,2)) t(ns_id,network_id)",
                "ns": "select 1 ns_id union all select 2",
                "code": """select 'ffs' negotiation_arrangement,'CPT' billing_code_type,*
                    from (values (1,'99213'), (2,'D1111')) t(code_id,billing_code)""",
                "price_term": """select 'professional' billing_class, ['11'] service_code, *
                    from (values (1,'negotiated',1000000,[]),(2,'negotiated',1500000,[]),
                    (3,'percentage',9999999,[]),(4,'negotiated',123456,['TC']))
                    t(pt_id,negotiated_type,rate_e4,billing_code_modifier)""",
                "work/directory": """select i pid, 'King' county, 'Group '||i as label,
                    'Seattle' city,1 locations, 2 as size from range(1,3) t(i)""",
                "work/weights": """select i ps_id, i pid, 'primary' who,1 w from range(1,3) t(i)""",
                "part": """select * from (values (1,1,1,1),(1,1,2,2),(1,2,1,2),(1,1,1,3),
                    (1,1,1,4),(2,1,1,2),(1,3,1,2)) t(code_id,ps_id,ns_id,pt_id)""",
            }
            for name, query in tables.items():
                db.execute(
                    f"copy ({query}) to '{folder}/{name}.parquet' (format parquet)"
                )
            rc.mapping(db, folder)
            rc.network_map(db, folder)
            match = work / "match-1.parquet"
            rc.extract(db, folder / "part.parquet", match)
            masks = rc.memberships(db, folder)
            rc.reduce_part(
                db,
                match,
                masks,
                {1: ("King", "a", 2), 2: ("King", "b", 2)},
                work / "final-1.tsv",
            )
            with patch.multiple(
                rc, WEB=folder / "web", HF=folder / "hf", sources=lambda payer: []
            ):
                rc.export(db, folder)
                masks, rows = json.loads(
                    gzip.decompress((rc.WEB / "test/99213.json.gz").read_bytes())
                )
                self.assertEqual(
                    sorted((int(masks[r[0]], 16), r[1], r[-1]) for r in rows),
                    [(1, 1, 10000), (2, 1, 12500), (3, 2, 15000), (4, 1, 15000)],
                )

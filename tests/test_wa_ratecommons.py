import gzip
import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from scripts.wa_ratecommons import NETWORKS, PREFIX, package, prepare, summarize


class WorkplacePilot(unittest.TestCase):
    def test_wa_only_office_rates(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect() as db:
            root = Path(tmp)
            db.execute("create table n(network_id integer, file_names varchar[])")
            for i, slug in enumerate(NETWORKS):
                name = f"2026-10-01_cigna-health-life-insurance-company_{slug}_in-network-rates.json.gz"
                db.execute("insert into n values (?,?)", [i, [name]])
            tables = {
                "network": "from n",
                "ns": "select network_id ns_id, network_id from n",
                "pg_npi": "select unnest([1,1,2,3]) pg_id",
                "pli_pg": "select i pli_id, i pg_id from range(1,5) t(i)",
                "ps_pli": "select i ps_id, i pli_id from range(1,5) t(i)",
                "code": """select '2026-10' as release, 'ffs' negotiation_arrangement, *
                    from (values (1,'CPT','99213'),(2,'HCPCS','D1111'))
                    c(code_id,billing_code_type,billing_code)""",
                "price_term": """select 'professional' billing_class, '2026-10' as release, *
                    from (values (1,'negotiated',1000000,['11'],[]),
                        (2,'negotiated',2000000,['11'],[]),
                        (3,'negotiated',3000000,['11'],[]),
                        (4,'percentage',9900000,['11'],[]),
                        (5,'negotiated',9900000,['21'],[]),
                        (6,'negotiated',9900000,['11'],['TC']),
                        (7,'fee schedule',9000000,['11'],[]))
                    t(pt_id,negotiated_type,rate_e4,service_code,billing_code_modifier)""",
                "part": """select code_id, ns_id, ps_id, pt_id
                    from (values (1,1),(1,1),(1,2),(2,2),(3,3),(4,3),(1,4),(2,5),(3,6),(1,7))
                    t(ps_id,pt_id) cross join (values (1),(2)) c(code_id)
                    cross join (values (0),(8)) n(ns_id)""",
            }
            for name, query in tables.items():
                db.execute(f"copy ({query}) to '{root}/{name}.parquet' (format parquet)")
            prepare(db, root)
            rows = summarize(db, root / "part.parquet")
            self.assertEqual(rows, [("99213", 0, "negotiated", 3, 17500, 20000, 25000)])
            report = package(db, rows, root)
            self.assertEqual(report["r2"]["objects"], 2)
            bucket = root / "r2" / PREFIX / "99.json.gz"
            self.assertEqual(json.loads(gzip.decompress(bucket.read_bytes())),
                             {"99213": [[0, 0, 3, 17500, 20000, 25000]]})

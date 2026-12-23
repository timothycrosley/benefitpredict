import gzip
import json
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

import duckdb

from scripts import national_batch as batch
from scripts import national_catalog as catalog


class BatchTest(unittest.TestCase):
    def test_priority_and_shared_files(self):
        ids = ["12345FL0000001", "12345FL0000002", "12345TX0000001"]
        records = {
            i: [i[5:7], None, None, None, None, None, files]
            for i, files in zip(ids, (["a", "bad"], ["b"], ["b", "c"]), strict=True)
        }
        inputs = {
            "parity20/filings-2027": [
                {"state": i[5:7], "hios_id": i, "projected_member_months": w}
                for i, w in zip(ids, [1, 4, 3], strict=True)
            ],
            "pricecheck19/rates": [
                {
                    "sha256": h,
                    "finding": "price found" if h != "bad" else "empty payload",
                    "path": h,
                    "stored_bytes": 10,
                }
                for h in ("a", "b", "bad", "c")
            ],
        }
        with (
            patch.object(batch, "read", lambda name: inputs.get(name, [])),
            patch.object(Path, "read_bytes", return_value=json.dumps(records).encode()),
        ):
            self.assertEqual(
                [(s, h) for s, h, _, _ in batch.queue()],
                [("FL", "b"), ("FL", "a"), ("TX", "c")],
            )

    def test_rolling_dispatch(self):
        class Pool:
            def submit(self, func, job):
                f = Future()
                f.set_result(job[0])
                return f

        jobs = [(i, None, None, 100) for i in range(4)]
        with patch.object(batch.shutil, "disk_usage") as usage:
            usage.return_value.free = 900_000_000_000
            self.assertCountEqual(batch.rolling(Pool(), jobs, 2), range(4))
            usage.return_value.free = 400_000_000_001
            with self.assertRaises(OSError):
                list(batch.rolling(Pool(), jobs, 2))

    def test_backfill_within_state_only(self):
        order = []

        class Pool:
            def submit(self, func, job):
                order.append(job[1])
                f = Future()
                f.set_result(job[1])
                return f

        jobs = [
            ("PA", "large", None, 15_000_000_000),
            ("PA", "deferred", None, 15_000_000_000),
            ("PA", "small", None, 100),
            ("NC", "next", None, 100),
        ]
        with patch.object(batch.shutil, "disk_usage") as usage:
            usage.return_value.free = 920_000_000_000
            results = list(batch.rolling(Pool(), jobs, 4))
            self.assertEqual(order, ["large", "small", "deferred", "next"])
            self.assertCountEqual(results, order)
            with self.assertRaisesRegex(ValueError, "reservation"):
                list(batch.rolling(Pool(), [("PA", "huge", None, 31_000_000_000)], 1))

    def test_preserve_zip_year_and_null_premium(self):
        with tempfile.TemporaryDirectory() as d, duckdb.connect() as db:
            root = Path(d)
            (root / "TX.json").write_text(
                json.dumps({"48001": ["County", "1", "base"]})
            )
            data = {
                "id": "001",
                "issuer": "I",
                "name": "P",
                "rates": {"1": [None] * 8},
                "zips": ["75801"],
            }
            for path, year, key in [("TX", 2026, "base"), ("TX27", 2027, "48001")]:
                (root / path).mkdir()
                (root / path / (key + ".json")).write_text(
                    json.dumps({"year": year, "plans": [data]})
                )
            out = root / "out"
            out.mkdir()
            with patch.object(catalog, "BASE", root):
                report = catalog.build(db, "TX", 2026, catalog.Scan(set()), out)
            self.assertEqual(report["years"], [2026, 2027])
            decoded = json.loads(
                gzip.decompress((out / "TX/catalog.json.gz").read_bytes())
            )
            self.assertEqual(decoded["catalogs"]["TX27/48001"]["plans"], [data])
            with self.assertRaises(ValueError):
                catalog.check_plan({**data, "rates": {"1": [-1] * 8}})

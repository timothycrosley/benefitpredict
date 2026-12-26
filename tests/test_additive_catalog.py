"""Offline checks of supplemental marketplace publication gates."""

import gzip
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

from scripts import additive_catalog as cat

PID = "12345NM0010001"
SHA = "f" * 64


class TestCatalog(unittest.TestCase):
    def test_complete_schedule(self):
        rows = [(age, 1000 + i, 1200 + i, "7", SHA) for i, age in enumerate(cat.AGES)]
        result = cat.schedule(rows[::-1], SHA)
        self.assertEqual(result["monthly_cents"], list(range(1000, 1051)))
        self.assertEqual(result["tobacco_monthly_cents"], list(range(1200, 1251)))
        for bad in (
            rows[:-1],
            rows + [rows[0]],
            rows[1:] + [rows[1]],
            rows[1:] + [("0-14", 900, 899, "7", SHA)],
            rows[1:] + [("0-14", 900, 900, "8", SHA)],
            rows[1:] + [("0-14", 900, 900, "7", "a" * 64)],
        ):
            with self.assertRaises(ValueError):
                cat.schedule(bad, SHA)

    def test_conditional_terms(self):
        base = {
            "id": PID + "-01",
            "ded": [3000],
            "max": [8500],
            "benefits": {"Primary care": "$20"},
        }
        csr = dict(base, id=PID + "-04", ded=[500])
        self.assertEqual(dict(cat.summary([csr, base], PID))["Deductible"], "$3,000.00")
        for bad in ([csr], [base, base], [base, dict(csr, id="other-04")], csr):
            with self.assertRaises(ValueError):
                cat.summary(bad, PID)

    def test_multiple_tiers(self):
        p = "88380VA0990018"
        service = {
            "in_network": "45%",
            "preferred_network": "20%",
            "limitations": "after deductible",
        }
        terms = {
            "plan": p,
            "contract": "0ABC",
            "benefits": {
                "services": {"hospital": service},
                "deductible_cents": [100000, 200000],
                "separate_drug_deductible_cents": [50000, None],
            },
        }
        display = dict(cat.summary(terms, p))
        self.assertEqual(display["Drug deductible (individual)"], "$500.00")
        self.assertNotIn("Drug deductible (family)", display)
        for v in service.values():
            self.assertIn(v, display["Hospital"])
        with self.assertRaises(ValueError):
            cat.summary(terms, PID)

    def test_supplement_and_conflicts(self):
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.executescript("""
          create table official_supply(state,county,plan,name,metal,formulary,standard_benefits,
            premium_ready,zip_status,sha,submission);
          create table offering(state,county,plan,issuer,carrier,prior);
          create table official_benefit(plan,terms);
          create table premium_library(state,county,plan,source_sha);
          create table source(sha,url);
        """)
        con.execute(
            "insert into official_supply values('CT','09001',?,'Gold','Gold',null,0,0,'partial',?,null)",
            [PID.replace("NM", "CT"), SHA],
        )
        con.execute(
            "insert into offering values('CT','09001',?,'12345','Carrier','official')",
            [PID.replace("NM", "CT")],
        )
        pid = PID.replace("NM", "CT")

        def rows(old):
            return cat.listings(con, "CT", old, {"09001"}, {}, cat.Scan(set()))

        with self.assertRaisesRegex(ValueError, "Conflicting county"):
            rows({("09001", pid)})
        selected = rows(set())
        plan = selected["09001"][0]
        self.assertEqual(plan["zip_status"], "partial")
        self.assertIsNone(plan["premium"])
        self.assertIsNone(plan["benefits"])
        with (
            patch.dict(cat.EXPECTED, CT=(1, 1, 1, 0, 0)),
            tempfile.TemporaryDirectory() as tmp,
            duckdb.connect(
                config={"threads": 1, "max_temp_directory_size": "0GB"}
            ) as db,
        ):
            root = Path(tmp)
            (root / "CT").mkdir()
            files = {}
            package = cat.export(db, root, "CT", selected, files)
            web = package["counties"]["09001"]
            path = root / web["path"]
            self.assertEqual(cat.hashfile(path), web["sha256"])
            self.assertEqual(
                json.loads(gzip.decompress(path.read_bytes()))["plans"], [plan]
            )
            library = db.execute(
                "select plan_json from read_parquet(?)",
                [str(root / package["parquet"])],
            ).fetchone()
            self.assertEqual(json.loads(library[0]), plan)
        con.execute("insert into offering select * from offering")
        with self.assertRaisesRegex(ValueError, "Conflicting county"):
            rows(set())

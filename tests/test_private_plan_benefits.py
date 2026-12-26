"""Synthetic private RMHP export and offline lookup."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benefitpredict import Dataset
from scripts.marketplace_dashboard import export_plan_benefits


class PrivatePlanBenefitsTest(unittest.TestCase):
    def setUp(self):
        build = Path(__file__).resolve().parents[1] / "build"
        build.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=build)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        market = self.root / "CO"
        market.mkdir()
        self.dataset = Dataset(market)
        self.pid = "97879CO0350001"
        self.alt = "97879CO0380029"

        def record(pid, ded, counties):
            return {
                "rmhp": {
                    "contract": pid + "-01",
                    "name": "Sample",
                    "metal": "Gold",
                    "network": "Sample",
                    "counties": counties,
                    "deductibles": ded,
                    "limit": [1000000, 2000000],
                    "drug": "Tier 1 exempt",
                    "services": {
                        "primary": "Visits 1-3 waived, then $50",
                        "specialist": "Designated $10, other network $25",
                    },
                    "scope": "Standard version only",
                    "source": f"https://www.uhc.com/ifp/sbc.{pid}-01.en.2027.pdf",
                    "source_sha": "a" * 64,
                    "cms_control_sha": "b" * 64,
                }
            }

        self.data = {
            "plans": [[self.pid], [self.alt]],
            "benefits": {
                self.pid: record(
                    self.pid, [[175000, 350000], [275000, 550000]], ["08029", "08077"]
                ),
                self.alt: record(self.alt, [[0, 0]], ["08029"]),
            },
            "counties": {
                "CO": {"08029": ["Delta", [[0], [1]]], "08077": ["Mesa", [[0]]]}
            },
        }
        self.manifest = {
            "private": True,
            "plan_benefits": export_plan_benefits(self.root, self.data),
        }
        self.write_manifest()

    def write_manifest(self):
        (self.root / "manifest.json").write_text(json.dumps(self.manifest))

    @patch(
        "benefitpredict.downloads.urlopen",
        side_effect=AssertionError("Network request"),
    )
    def test_offline(self, remote):
        lookup = self.dataset.plan_benefits
        self.assertEqual(
            [r["county"] for r in lookup(plan_id=self.pid)], ["08029", "08077"]
        )
        (row,) = lookup(plan_id=self.pid, county="08029")
        self.assertEqual(row["designated_deductible_cents"], [175000, 350000])
        self.assertEqual(row["network_deductible_cents"], [275000, 550000])
        self.assertEqual(row["oop_limit_cents"], [1000000, 2000000])
        self.assertIn("other network $25", row["specialist"])
        self.assertIn("Tier 1 exempt", row["separate_drug_terms"])
        self.assertIn("after any required deductible", row["office_conditions"])
        self.assertEqual(row["source_sha"], "a" * 64)
        (other,) = lookup(plan_id=self.alt)
        self.assertIsNone(other["designated_deductible_cents"])
        self.assertEqual(other["network_deductible_cents"], [0, 0])
        self.assertIn("Visits 1-3 waived", other["primary_care"])
        self.assertFalse(list(lookup(plan_id=self.alt, county="08077")))
        self.assertFalse(list(lookup(plan_id=self.pid, year=2026)))
        self.assertFalse(list(lookup(plan_id="x' OR 1=1")))
        for county in ("8029", 8029, ""):
            with self.assertRaises(ValueError):
                list(lookup(plan_id=self.pid, county=county))
        remote.assert_not_called()

    def test_scope_and_integrity(self):
        self.manifest["private"] = False
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "checksum"):
            list(self.dataset.plan_benefits(plan_id=self.pid))
        self.manifest["private"] = True
        self.write_manifest()
        (self.dataset.path / "plan_benefits.parquet").write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "checksum"):
            list(self.dataset.plan_benefits(plan_id=self.pid))
        self.data["benefits"][self.pid]["rmhp"]["counties"].append("08029")
        with self.assertRaisesRegex(ValueError, "county mismatch"):
            export_plan_benefits(self.root, self.data)

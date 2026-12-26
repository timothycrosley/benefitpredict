"""Private formulary export and offline Python reader, using synthetic data."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benefitpredict import Dataset
from scripts.marketplace_dashboard import export_formulary


class FormularyTests(unittest.TestCase):
    def setUp(self):
        build = Path(__file__).resolve().parents[1] / "build"
        build.mkdir(exist_ok=True)
        temp = TemporaryDirectory(dir=build)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        market = self.root / "VA"
        market.mkdir()
        self.reader = Dataset(market)
        self.source = {
            "plans": ["p1", "p2"],
            "drugs": [
                (str(i), "Example " + str(i), "tier", 1, 0, 1) for i in range(1, 520)
            ],
            "held": ["900"],
            "date": "2026-12-20",
            "source": "https://example.org/formulary",
            "sha": "a" * 64,
        }
        self.manifest = {
            "private": True,
            "formulary": export_formulary(self.root, self.source),
        }
        self.write_manifest()

    def write_manifest(self):
        (self.root / "manifest.json").write_text(json.dumps(self.manifest))

    @patch(
        "benefitpredict.downloads.urlopen",
        side_effect=AssertionError("network request"),
    )
    def test_offline_lookup(self, remote):
        lookup = self.reader.formulary
        self.assertEqual(len(list(lookup(plan_id="p1"))), 519)
        (row,) = lookup(plan_id="p2", rxnorm_id="150")
        self.assertEqual(row["drug_name"], "Example 150")
        self.assertIs(row["prior_authorization"], True)
        self.assertIs(row["step_therapy"], False)
        self.assertIs(row["quantity_limit"], True)
        self.assertEqual(row["source_sha"], self.source["sha"])
        self.assertEqual(list(lookup(plan_id="p2", drug_name=" eXaMpLE  150 ")), [row])
        self.assertFalse(list(lookup(plan_id="p2", drug_name="%")))
        self.assertFalse(list(lookup(plan_id="p2' OR 1=1")))
        self.assertFalse(list(lookup(plan_id="p1", year=2026)))
        self.assertFalse(list(lookup(plan_id="p1", rxnorm_id="999")))
        (held,) = lookup(plan_id="p1", rxnorm_id="900")
        self.assertEqual(held["status"], "conflicting tiers")
        for key in (
            "drug_tier",
            "quantity_limit",
            "prior_authorization",
            "step_therapy",
        ):
            self.assertIsNone(held[key])
        for query in (
            {"rxnorm_id": "0x1"},
            {"drug_name": " "},
            {"rxnorm_id": "1", "drug_name": "example"},
        ):
            with self.assertRaises(ValueError):
                list(lookup(plan_id="p1", **query))
        remote.assert_not_called()

    def test_checksum_failure_and_duplicate_keys(self):
        self.manifest["private"] = False
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "checksum"):
            list(self.reader.formulary(plan_id="p1"))
        self.manifest["private"] = True
        self.write_manifest()
        (self.reader.path / "formulary.parquet").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "checksum"):
            list(self.reader.formulary(plan_id="p1"))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            export_formulary(self.root, self.source | {"held": ["1"]})

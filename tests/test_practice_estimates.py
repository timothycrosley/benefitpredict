"""Offline practice summary semantics for the national calculator."""

import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from statistics import median
from unittest.mock import patch

from benefitpredict import Care, Claim, Dataset
from benefitpredict.pricing import Estimate, _prices


class PracticeEstimates(unittest.TestCase):
    def test_unobserved_midpoint_preserves_basis_and_warns(self):
        rates = [1000, 1000, 3000, 4000]
        midpoint = int(median(rates))
        self.assertNotIn(midpoint, rates)
        dataset = Dataset(Path("synthetic/TX"))
        row = {
            "network": "test",
            "code": "99213",
            "provider_id": 0,
            "basis": "negotiated",
            "cents": [midpoint],
        }
        care = Care(events=[Claim("pcp", code="99213", provider_id=0)])
        with (
            patch.object(dataset, "_county", return_value="48201"),
            patch.object(dataset, "_market_rows", return_value=[row]),
        ):
            selection = _prices(dataset, "48201", care)["test"]["99213"]
        self.assertEqual(row["usd"], (Decimal("20.00"),))
        self.assertEqual(selection["allowed_cents"], midpoint)
        self.assertEqual(selection["provenance"]["basis"], "negotiated")
        self.assertEqual(selection["provenance"]["cents"], [midpoint])
        estimate = Estimate(
            id="p",
            name="Test",
            carrier="Test",
            metal="Gold",
            network="test",
            evidence="exact",
            year=2027,
            state="TX",
            county="48201",
            revision="test",
            policy_version="test",
            status="incomplete",
            estimated_limits=False,
            gross_monthly=None,
            monthly_premium=None,
            subsidy=None,
            premiums=None,
            care=None,
            annual_cost=None,
            worst_case=None,
            issues=(),
            breakdown=[selection, selection],
            assistance={},
            provenance={},
        )
        self.assertEqual(estimate.explain().count("Practice estimates"), 1)
        self.assertNotIn("Practice estimates", replace(estimate, state="WA").explain())
        for source in (None, {}, {"provider_id": 0}, {"cents": [midpoint]}):
            explicit = replace(estimate, breakdown=[{"provenance": source}])
            self.assertNotIn("Practice estimates", explicit.explain())
        self.assertNotIn("inpatient billing", estimate.explain())
        for setting in ("inpatient", "mixed inpatient evidence"):
            source = {**selection["provenance"], "setting": setting}
            charge = {**selection, "provenance": source}
            warning = replace(estimate, breakdown=[charge, charge]).explain()
            self.assertEqual(warning.count("inpatient billing"), 1)
            self.assertIn("only part of a stay", warning)

    def test_setting_annotations_preserve_selection_and_ambiguity(self):
        dataset = Dataset(Path("synthetic/AZ"))
        care = Care(events=[Claim("imaging", code="73721", provider_id=19)])
        price = {
            "network": "A",
            "code": "73721",
            "provider_id": 19,
            "basis": "negotiated",
            "cents": [35064],
        }
        for setting in ("inpatient", "mixed inpatient evidence", None):
            flagged = {**price, "setting": setting}
            other = {**price, "network": "B", "cents": [8915]}
            rows = [flagged, other]
            with patch.object(dataset, "prices", return_value=rows):
                result = _prices(dataset, "04013", care)
                selected = result["A"]["73721"]
                self.assertEqual(selected["allowed_cents"], 35064)
                self.assertEqual(selected["provenance"].get("setting"), setting)
                self.assertEqual(result["B"]["73721"]["allowed_cents"], 8915)
                # A conflicting row in A must still prevent choosing either amount.
                rows.append({**price, "cents": [40000]})
                self.assertEqual(_prices(dataset, "04013", care), {"B": result["B"]})

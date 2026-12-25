"""Controls for Illinois product-only pricing continuity evidence."""

import unittest

from scripts.discovery_il_routes import (
    OTHER,
    SAME,
    STRICT,
    active_name,
    summarize,
    tier,
)


class RouteEvidence(unittest.TestCase):
    def test_continuity_requires_priced_historical_county(self):
        self.assertEqual(tier("36096", SAME, True, True), STRICT)
        self.assertEqual(tier("36096", SAME, False, True), OTHER)
        self.assertEqual(tier("36096", SAME, True, False), "no_local_evidence")
        for changed in ("added county", "new plan", "area ID change"):
            self.assertEqual(tier("11574", changed, True, True), OTHER)
        for issue in ("identity conflict", "ZIP change", "metal change"):
            self.assertEqual(tier("11574", issue, True, True), "held_conflict")

    def test_inpatient_and_off_exchange_overrule_continuity(self):
        self.assertEqual(tier("42529", SAME, True, True), "held_inpatient")
        self.assertEqual(tier("54322", SAME, True, True), "held_off_exchange")

    def test_shared_product_requires_named_hcsc_file(self):
        p = {"HIOS PRODUCT ID": "36096IL081", "PLAN MARKETING NAME": "Example plan"}
        direct = active_name("36096", p, "BlueCare Direct HMO", "", {})
        precision = active_name("36096", p, "Blue Precision HMO", "", {})
        self.assertEqual(direct[0], "Example plan")
        self.assertNotEqual(direct[1], precision[1])

    def test_other_product_or_ancillary_rejected(self):
        p = {"HIOS PRODUCT ID": "11574IL001"}
        oscar = {"11574IL001": {"network": "Choice", "url": "056"}}
        with self.assertRaises(ValueError):
            active_name("11574", p, "Choice", "042", oscar)
        with self.assertRaises(ValueError):
            active_name("42529", {}, "", "_AWNETWORKEXGN_", {})

    def test_summary_does_not_sum_plans_per_county(self):
        rows = [
            {"hios_id": "same", "county": c, "basket": 3, "comparable": 1}
            for c in ("17001", "17003")
        ]
        self.assertEqual(
            summarize(rows),
            {
                "pairs": 2,
                "plans": 1,
                "counties": 2,
                "basket_pairs": 6,
                "comparable_pairs": 2,
            },
        )

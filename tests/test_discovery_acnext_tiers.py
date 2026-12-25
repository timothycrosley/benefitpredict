import unittest

from scripts.discovery_acnext_tiers import FOUR, SIX, TYPES, check_tiers


def fixture(labels):
    return {
        "marketing_name": "Example Signature" if labels == FOUR else "Other",
        "formulary": [
            {
                "drug_tier": label,
                "mail_order": mail,
                "cost_sharing": [{"pharmacy_type": channel}],
            }
            for label in sorted(labels)
            for mail, channel in TYPES.items()
        ],
    }


class TierTests(unittest.TestCase):
    def test_distinct_labels(self):
        for labels in (FOUR, SIX):
            self.assertEqual(check_tiers(fixture(labels)), len(labels))

    def test_missing_and_repeated_channels(self):
        r = fixture(FOUR)
        r["formulary"].pop()
        with self.assertRaises(ValueError):
            check_tiers(r)
        r["formulary"].append(r["formulary"][0])
        with self.assertRaises(ValueError):
            check_tiers(r)

    def test_conflicting_name(self):
        r = fixture(SIX)
        r["marketing_name"] = "Example Signature"
        with self.assertRaises(ValueError):
            check_tiers(r)

    def test_mismatched_channel(self):
        r = fixture(SIX)
        r["formulary"][0]["cost_sharing"][0]["pharmacy_type"] = "1-MONTH-IN-RETAIL"
        with self.assertRaises(ValueError):
            check_tiers(r)

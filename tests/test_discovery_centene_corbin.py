"""Synthetic table examples covering the two outpatient benefit columns."""

import unittest

from scripts.discovery_centene_corbin import parse


def chart(office, other):
    lines = [" " * 47 + x for x in [*office, "Other Outpatient Services:", *other]]
    return {
        "mental": [
            *lines,
            "Outpatient services" + " " * 65 + "Not covered",
            "Prior authorization may be required. Covered No",
            "Limit. (Primary Care Provider (PCP) and other",
            "practitioner office visits do not require prior",
            "authorization.)",
        ],
        "provider": [
            "without a referral",
            "after your deductible has been met, if a deductible applies",
        ],
    }


class TestCorbin(unittest.TestCase):
    def test_distinct_outpatient(self):
        v = parse(
            chart(
                ["Office Visit: $25 Copay /", "visit; deductible does not", "apply;"],
                ["20% Coinsurance"],
            )
        )
        self.assertEqual(v["office_copay_usd"], 25)
        self.assertTrue(v["office_deductible_waived"])
        self.assertEqual(v["other_outpatient_coinsurance_pct"], 20)
        self.assertFalse(v["other_outpatient_deductible_waived"])

    def test_deductible(self):
        row = chart(["Office Visit: No charge;"], ["No charge", "No charge"])
        self.assertFalse(parse(row)["office_deductible_waived"])
        row["mental"].pop()
        with self.assertRaises(ValueError):
            parse(row)

    def test_zero_before_deductible(self):
        v = parse(
            chart(
                ["Office Visit: $35 Copay /", "visit; deductible does not", "apply;"],
                ["No charge; deductible does", "not apply"],
            )
        )
        self.assertTrue(v["other_outpatient_deductible_waived"])
        self.assertEqual(v["office_copay_usd"], 35)

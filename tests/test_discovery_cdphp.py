"""County and scope controls for the CDPHP audit."""

import unittest

from scripts import discovery_cdphp as ny
from scripts import discovery_cdphp_rates as rates


class CountyProof(unittest.TestCase):
    def test_contract(self):
        start = "Our Service Area consists of the following\n counties: "
        self.assertEqual(ny.contract_counties(start + "Schoharie."), ["Schoharie"])
        self.assertEqual(
            ny.contract_counties(start + "Warren, Orange, and Ulster."),
            ["Orange", "Ulster", "Warren"],
        )
        with self.assertRaises(ValueError):
            ny.contract_counties(start + "Orange, Orange.")

    def test_special_areas(self):
        plans = {
            "a": {"area": "all", "eligibility": "adult"},
            "c": {"area": "cat", "eligibility": "adult"},
            "k": {"area": "all", "eligibility": ny.CHILD},
        }
        prior = {("a", "1"): True, ("a", "2"): True, ("c", "1"): True, ("c", "2"): True}
        links = ny.compare(plans, {"all": ["1", "2"], "cat": ["2"]}, prior)
        self.assertEqual(len(links["child_only"]), 2)
        self.assertEqual(len(links["retained"]), 3)
        self.assertEqual(links["held"], [{"plan_id": "c", "county": "1"}])

    def test_partial_county_not_imputed(self):
        with self.assertRaisesRegex(ValueError, "restricted"):
            ny.shape(
                [
                    {
                        "Service Area ID": ny.AREA,
                        "County Name": "Orange",
                        "Partial County": "Yes",
                    }
                ],
                {"Orange": "36071"},
            )

    def test_rates_strict_cents(self):
        sample = " $1,234.15"
        self.assertEqual(rates.amount_rows(sample * 66), [[123415] * 11] * 6)
        with self.assertRaises(ValueError):
            rates.amount_rows(sample * 65)

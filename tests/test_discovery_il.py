"""Synthetic controls for the private Illinois geography and premium review."""

import unittest
from pathlib import Path

from scripts import discovery_il as il

PID = "12345IL0010001"
PLAN = {
    "hios_id": PID,
    "issuer": "12345",
    "state": "IL",
    "year": "2027",
    "network": "ILN001",
    "service_area": "ILS001",
    "product": "12345IL001",
    "name": "Example",
    "metal": "Expanded Bronze",
    "plan_type": "HMO",
    "exchange": "Both",
    "validation": "Published",
    "published": "Yes",
    "effective": "2027-01-01",
    "expiration": "2027-12-31",
}
OFFER = dict(PLAN, county="17031", rating_area="1", partial="0", zips="")


def sample():
    return {
        "plans": {PID: {"name": "Example", "metal": "Bronze", "carrier": "United"}},
        "links": [{"hios_id": PID, "county": "17031", "area": "1"}],
    }


class IllinoisDiscovery(unittest.TestCase):
    def test_intersection_and_orphan(self):
        counties = {
            "Lake": ("17097", "2"),
            "McHenry": ("17111", "2"),
            "Cook": ("17031", "1"),
        }
        self.assertEqual(il.project({"2"}, {"Lake", "Cook"}, counties), {"17097": "2"})
        with self.assertRaises(ValueError):
            il.project({"1", "2"}, {"Lake"}, counties)
        with self.assertRaises(ValueError):
            il.names("Cook, Cook")

    def test_independent_count_bands_cover_each_county(self):
        source = il.read(Path("site/us/data/IL.json"))
        county = {v[0].removesuffix(" County"): (k, v[1]) for k, v in source.items()}
        counts = {
            county[name][0]: hi for hi, v in il.BANDS.items() for name in il.names(v)
        }
        self.assertEqual(len(il.validate_bands(county, counts)), 102)
        counts["17031"] = 80
        with self.assertRaises(ValueError):
            il.validate_bands(county, counts)

    def test_plan_and_network_keys(self):
        data = sample()
        match = il.rbis_check(data, [PLAN], [OFFER])
        self.assertEqual(match["matched_counties"], 1)
        self.assertEqual(data["plans"][PID]["network_id"], "ILN001")
        self.assertEqual(data["plans"][PID]["rbis"]["metal"], "Expanded Bronze")
        for change in (
            {"issuer": "55555"},
            {"exchange": "Off the Exchange"},
            {"metal": "Gold"},
            {"published": "No"},
            {"expiration": "2028-01-01"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                il.rbis_check(sample(), [PLAN | change], [OFFER])

    def test_rejects_duplicate_missing_wrong_area_and_partial_county(self):
        for offers in (
            [],
            [OFFER, OFFER],
            *[
                [OFFER | change]
                for change in (
                    {"zips": "60001"},
                    {"partial": "1"},
                    {"county": "17033"},
                    {"rating_area": "2"},
                    {"network": "ILN002"},
                    {"service_area": "ILS002"},
                )
            ],
        ):
            with self.subTest(offers=offers), self.assertRaises(ValueError):
                il.rbis_check(sample(), [PLAN], offers)

    def test_missing_rates_never_filled_for_another_issuer(self):
        data = sample()
        key = (PID, "1", "21")
        celtic = ("27833IL0140019", "1", "21")
        rates = {
            key: (500, None, "No Preference"),
            celtic: (900, None, "No Preference"),
        }
        row = {
            "state": "IL",
            "hios_id": PID,
            "area": "1",
            "age_band": "21",
            "monthly_cents": "550",
            "tobacco_monthly_cents": "",
            "tobacco_rule": "No Preference",
        }
        audit, prices = il.compare_prices(data, [row], rates)
        self.assertEqual(audit["cms_changes_from_initial"], {"United": 1})
        self.assertEqual(prices[key[:2]], 550)
        self.assertEqual(prices[celtic[:2]], 900)
        for rows in (
            [],
            [row, row],
            [row | {"age_band": "22"}],
            [row, row | {"hios_id": celtic[0]}],
        ):
            with self.assertRaises(ValueError):
                il.compare_prices(sample(), rows, rates)

    def test_unique_minimum_and_diagnostic_benchmark(self):
        plans = {k: {"metal": "Silver", "carrier": "Celtic"} for k in "ABC"}
        links = [{"hios_id": k, "area": "1", "county": "17031"} for k in plans]
        rates = {("A", "1"): 1000, ("B", "1"): 1010, ("C", "1"): 1020}
        refs = [
            {
                "county": "17031",
                "metal": "Silver",
                "issuer": "Celtic",
                "retained": True,
                "page": p,
                "monthly_cents": c,
            }
            for p, c in [(16, 1000), (18, 1010)]
        ]
        factors = {"A": "1", "B": "1", "C": "1.015"}
        result, _ = il.minima(plans, links, rates, refs, factors)
        self.assertEqual(result, {"minimum_match": 1, "benchmark_match_other_rank": 1})
        rates["B", "1"] = 1000
        result, _ = il.minima(plans, links, rates, refs, factors)
        self.assertEqual(result["minimum_unresolved"], 1)

"""Synthetic checks for the retained household schedules and provider joins."""

import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from scripts.discovery_households import FAMILY, dc_bands, vt_bands
from scripts.discovery_office import term
from scripts.discovery_office_review import billing, resolved
from scripts.discovery_rates import DATES, PREFIX, scan
from scripts.discovery_renewals import continuity


class HouseholdTests(unittest.TestCase):
    def test_grouped_ages(self):
        values = list(range(100, 136))
        cells = dc_bands(values)
        self.assertEqual(len(cells), 51)
        self.assertEqual(cells[:14], [100] * 7 + [101] * 7)
        self.assertEqual(cells[-5:], [134] + [135] * 4)
        for bad in [values[:-1], values[::-1], [True] + values[1:]]:
            with self.assertRaises(ValueError):
                dc_bands(bad)

    def test_family_is_separate_from_per_age(self):
        d = {
            "Age": "Family-Tier Rates",
            "Rate Effective Date": DATES[0],
            "Rate Expiration Date": DATES[1],
            "Market Coverage": "Individual",
            "Rating Area ID": "Rating Area 1",
            "Individual Tobacco Rate": "",
            "Tobacco": "",
            "HIOS Issuer ID": "12345",
            "Plan ID": "12345VT0040010",
        }
        d.update(
            zip(
                FAMILY,
                ["100", "200", "180", "180", "180", "270", "270", "270"],
                strict=True,
            )
        )
        self.assertEqual(
            vt_bands(d), [10000, 20000, 18000, 18000, 18000, 27000, 27000, 27000]
        )
        for k, v in [
            ("Age", "21"),
            ("Rate Effective Date", "2026-01-01"),
            (FAMILY[6], "299"),
            ("Market Coverage", "Small Group"),
            ("Tobacco", "No Preference"),
        ]:
            with self.assertRaises(ValueError):
                vt_bands({**d, k: v})

    def test_quarantine_callback_preserves_original_row(self):
        name = PREFIX + "1_20261020"
        stub = SimpleNamespace(
            namelist=lambda: ["RBIS.control.txt", name + ".zip"],
            getinfo=lambda n: SimpleNamespace(header_offset=0),
            read=lambda n: ("Filename\tRecords\n" + name + ".dat\t1\n").encode(),
        )
        header = b"Plan ID|Rate Effective Date|Rate Expiration Date|Age|Tobacco|Rating Area ID|Individual Rate|Individual Tobacco Rate||||||||HIOS Issuer ID|Market Coverage\n"
        pid = "12345RI0040010"
        row = (
            pid
            + "|2026-01-01|2026-12-31|21|No Preference|Rating Area 1|123.00|||||||||12345|Individual\n"
        ).encode()
        seen = []
        with patch("scripts.discovery_rates.member", return_value=iter([header, row])):
            data, bad, *_ = scan(stub, [pid], on_reject=lambda *args: seen.append(args))
        self.assertEqual((data, bad), ({}, {pid}))
        self.assertEqual(seen[0][1:], (row, name + ".zip", 2))


class LinkTests(unittest.TestCase):
    def test_county_and_issuer_scoping(self):
        pid = "12345ID0010001"
        plan = {
            "Service Area ID": "IDS001",
            "Network ID": "IDN001",
            "Plan Type": "PPO",
            "HIOS Product ID": pid[:10],
            "HIOS Plan ID": pid,
            r"QHP\Non QHP": "Both",
            "Plan Marketing Name": "new",
        }
        history = (
            {
                pid: {
                    "NETWORK ID": "IDN001",
                    "SERVICE AREA ID": "IDS001",
                    "PLAN TYPE": "PPO",
                    "HIOS PRODUCT ID": pid[:10],
                    "PLAN ID": pid + "-01",
                    "ISSUER ID": pid[:5],
                    "PLAN MARKETING NAME": "old",
                }
            },
            {
                (pid[:5], "IDN001"): {"NETWORK NAME": "correct"},
                ("99999", "IDN001"): {"NETWORK NAME": "wrong"},
            },
            {(pid[:5], "IDS001", "16001"): []},
        )
        self.assertEqual(
            continuity(pid, plan, ["16001"], history)["network_2026"], "correct"
        )
        with self.assertRaises(ValueError):
            continuity(pid, plan, ["16001", "16003"], history)
        history[2][pid[:5], "IDS001", "16001"] = ["12345"]
        with self.assertRaises(ValueError):
            continuity(pid, plan, ["16001"], history)

    def test_scope(self):
        p = {
            "billing_class": "professional",
            "service_code": ["11", "12"],
            "negotiated_type": "negotiated",
            "negotiated_rate": Decimal("11.10"),
            "setting": "outpatient",
        }
        self.assertTrue(term(p, False))
        self.assertFalse(term(p, True))
        self.assertTrue(term(dict(p, setting=None), True))
        for k, v in [
            ("setting", "inpatient"),
            ("billing_class", "institutional"),
            ("service_code", ["21"]),
            ("negotiated_rate", Decimal("1.101")),
            ("additional_information", "condition"),
            ("billing_code_modifier", ["26"]),
            ("negotiated_type", "percentage"),
        ]:
            with self.subTest(k=k):
                self.assertFalse(term({**p, k: v}, False))

    def test_multiple_billers_and_incompatible_amounts(self):
        candidate = (
            "npi",
            "company",
            "99213",
            "role",
            "16001",
            12,
            ("negotiated", 8000),
        )
        same = (*candidate[:5], 13, candidate[-1])
        self.assertEqual(list(resolved([candidate, same]).values()), [{12, 13}])
        for conflict in [
            (candidate[0], "other", *candidate[2:]),
            ("other", *candidate[1:-1], ("negotiated", 8100)),
        ]:
            self.assertFalse(resolved([candidate, conflict]))
        g = {"tin": {"type": "npi", "value": "1000000000"}, "npi": [1000000000]}
        self.assertTrue(billing({"provider_groups": [g]}))
        self.assertIsNone(billing({"provider_groups": [g, g]}))
        self.assertIsNone(billing({"provider_groups": [dict(g, npi=[1000000001])]}))

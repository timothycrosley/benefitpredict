"""Synthetic checks for offline split ZIP review."""

import unittest
from unittest.mock import patch

from scripts import discovery_tiger as t
from scripts.discovery_centene_geography import keys, lookup


class TigerTests(unittest.TestCase):
    def test_range(self):
        row = {"LFROMHN": "199", "LTOHN": "101", "PARITYL": "O", "OFFSETL": "N"}
        self.assertTrue(t.side(row, "L", 101))
        self.assertFalse(t.side(row, "L", 120))
        self.assertFalse(t.side(row, "L", 201))
        for key, value in [
            ("OFFSETL", "Y"),
            ("PARITYL", "E"),
            ("LTOHN", "100"),
            ("LFROMHN", "199A"),
        ]:
            self.assertIsNone(t.side({**row, key: value}, "L", 111))
        self.assertIsNone(t.road("12-B Main St"))
        self.assertIsNone(t.road("PO BOX 15"))
        self.assertEqual(t.road("12 N Main St"), t.road("12 North Main Street"))

    def test_suite_tokens(self):
        from scripts.discovery_centene_office import suite

        s = {
            "npi": "a",
            "city": "Home",
            "state": "XX",
            "postal": "99999",
            "street": "45 N Main St",
            "suite": "Ste 284W",
        }
        t2 = {**s, "suite": "Suite 284W"}
        self.assertFalse(t.suite(s, [t2]))
        self.assertTrue(t.suite(s, [t2], suite))
        for unit in ["284W", "Suite 284", "Suite 284E", "Suite 0284W", ""]:
            self.assertFalse(t.suite(s, [{**t2, "suite": unit}], suite))

    def test_suites(self):
        s = {
            "npi": "x",
            "state": "XX",
            "city": "Home",
            "postal": "00001",
            "street": "2 Main St",
            "suite": "A",
        }
        self.assertTrue(t.suite(s, [s]))
        self.assertFalse(t.suite(s, [s, {**s, "suite": "B"}]))
        self.assertFalse(t.suite(s, [s, {**s, "suppressed_suite": "Y"}]))
        self.assertFalse(t.suite(s, []))

    def test_hospital_conflict(self):
        k = keys("XX", "00001", "Home", "2 Main St")
        self.assertIsNone(
            lookup(
                {k[0]: {("c", "a", "i")}, k[1]: {("b", "d", "z")}},
                "XX",
                "00001",
                "Home",
                "2 Main St",
            )
        )

    @patch.object(t, "zipareas", return_value={"00001": {"01001", "01003"}})
    @patch.object(t.Path, "exists", return_value=True)
    def test_boundary(self, *_):
        row = {
            "FULLNAME": "Main St",
            "LFROMHN": "199",
            "LTOHN": "101",
            "PARITYL": "O",
            "OFFSETL": "N",
            "ZIPL": "00001",
            "ZIPR": "",
            "TFIDL": "A",
            "TLID": "B",
        }
        face = {
            "TFID": "A",
            "STATEFP": "01",
            "COUNTYFP": "001",
            "STATEFP20": "01",
            "COUNTYFP20": "001",
            "ZCTA5CE20": "00001",
            "LWFLAG": "L",
        }

        def test(second, fields):
            def fake(county, kind, files):
                if kind == "faces":
                    return [(2, {**face, **fields})]
                return [(1, row)] if county == "01001" or second else []

            with patch.object(t, "read", side_effect=fake):
                return t.locate({("00001", "113 Main Street")})[0][0]["county"]

        self.assertEqual(test(False, {}), "01001")
        self.assertIsNone(test(True, {}))
        self.assertIsNone(test(False, {"ZCTA5CE20": "00002"}))
        self.assertIsNone(test(False, {"COUNTYFP20": "003"}))
        self.assertIsNone(test(False, {"LWFLAG": "W"}))

"""Tests with synthetic inputs and no carrier content."""

import gzip
import json
import unittest

from python.bp import Washington
from scripts.wa_scan import Scan


class PublicationTest(unittest.TestCase):
    def test_boundary(self):
        scan = Scan({"blocked wording"})
        for value in ("12345", "D1234", "1234U", 12345):
            scan.file("test.json.gz", gzip.compress(json.dumps({"id": value}).encode()))
        for value in (
            "A blocked-wording example",
            "12345 BLOCKED wording",
            "D1234 blocked wording",
        ):
            with self.assertRaises(ValueError):
                scan.file(
                    "test.json.gz", gzip.compress(json.dumps({"label": value}).encode())
                )
        for key in ("D1234", "group-a"):
            with self.assertRaises(ValueError):
                scan.file(
                    "king/part-a.json.gz", gzip.compress(json.dumps({key: []}).encode())
                )
        scan.file(
            "king/part-a.json.gz",
            gzip.compress(
                json.dumps(
                    {"12345": [[1, "network", "negotiated", "specialty", "", [12345]]]}
                ).encode()
            ),
        )

    def test_direct_lookup(self):
        reader = Washington.__new__(Washington)
        reader.codes = {
            "12345": "group-a",
            "12346": "group-a",
            "J1234": "J1234",
            "MS-DRG-001": "MS-DRG-001",
        }
        reader.groups = {
            "group-a": {
                "name": "Example",
                "codes": ["12345", "12346"],
                "part": "part-a",
            }
        }
        reader.index = {"networks": {"n": {"date": None, "link": "verified"}}}
        reader.plans = lambda *args: {
            "plans": [{"network": "n"}],
            "providers": [["Clinic", "City"]],
            "referrals": {},
        }
        reader.read = lambda name: (
            {"providers": [["Clinic", "City"]], "referrals": {}, "2027": {"plans": [{"network": "n"}]}}
            if name.endswith("/plans")
            else {
                k: [[0, "n", "negotiated", "role", "", [v]]]
                for k, v in [("12345", 1200), ("12346", 3500)]
            }
        )
        self.assertEqual(
            reader.resolve("12345,12345;j1234 001 D1234"),
            ["12345", "J1234", "MS-DRG-001"],
        )
        self.assertEqual(
            [p["prices"] for p in reader.lookup("King", codes="12345")], [[12]]
        )
        self.assertEqual(
            [p["code"] for p in reader.lookup("King", group="group-a")],
            ["12345", "12346"],
        )


if __name__ == "__main__":
    unittest.main()

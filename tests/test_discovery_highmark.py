"""Synthetic control cases for Highmark PA disclosures and approved schedules."""

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.discovery_highmark import (
    cell_cents,
    indexed,
    local_urls,
    normalized_hash,
    scan_header,
    validate_zone,
)


def example(market="individual"):
    return [
        {
            "reporting_plans": [
                {
                    "plan_id": "33709PA116",
                    "plan_id_type": "hios",
                    "plan_market_type": market,
                    "issuer_name": "Highmark, Inc.",
                    "plan_name": "DIRECT PAY:Highmark, Inc.:378000000328",
                }
            ],
            "in_network_files": [
                {
                    "description": "Local In-Network Negotiated Rates File",
                    "location": url,
                }
                for url in local_urls("base/", "328")
            ],
        }
    ]


class HighmarkReview(unittest.TestCase):
    def test_perry_exceptions_only(self):
        self.assertEqual(cell_cents("689.9", "42099"), 68990)
        self.assertEqual(cell_cents("527.89", "42099"), 52789)
        self.assertEqual(cell_cents("$1,008.90", "42041"), 100890)
        self.assertIsNone(cell_cents("689.9", "42041"))
        self.assertIsNone(cell_cents("667", "42099"))
        self.assertIsNone(cell_cents("689.999", "42099"))

    def test_partial_zip_and_issuer_required(self):
        p = {
            "state": "PA",
            "year": "2027",
            "issuer": "33709",
            "hios_id": "33709PA1160001",
            "product": "33709PA116",
            "network": "PAN004",
            "service_area": "PAS001",
            "published": "Yes",
            "exchange": "Both",
            "effective": "2027-01-01",
            "expiration": "2027-12-31",
        }
        valid = {**p, "zips": "", "partial": "0"}
        self.assertEqual(validate_zone(p, valid, "AC"), "328")
        with self.assertRaises(ValueError):
            validate_zone(p, {**valid, "partial": "1"}, "AC")
        with self.assertRaises(ValueError):
            validate_zone(p, valid, "AD")
        with self.assertRaises(ValueError):
            validate_zone(p, {**valid, "issuer": "79962"}, "AC")

    def test_only_direct_local_parts(self):
        self.assertEqual(indexed(example(), "378", "base/"), {"33709PA116": {"328"}})
        self.assertFalse(indexed(example("group"), "378", "base/"))
        self.assertFalse(indexed(example(), "363", "base/"))
        items = example()
        items[0]["in_network_files"].pop()
        with self.assertRaises(ValueError):
            indexed(items, "378", "base/")

    def test_provider_headers(self):
        def sample(names):
            return io.BytesIO(
                json.dumps(
                    {
                        "provider_references": [{"network_name": names}],
                        "in_network": [
                            {"negotiated_prices": [{"negotiated_type": "derived"}]}
                        ],
                    }
                ).encode()
            )

        _, counts, kind = scan_header(sample(["KHPW"]))
        self.assertEqual(kind, "derived")
        self.assertEqual(counts, {"KHPW": 1})
        for names in ([], ["KHPW", "PPO"]):
            with self.assertRaises(ValueError):
                scan_header(sample(names))

    def test_ignore_mtime_only(self):
        with TemporaryDirectory() as folder:
            file = Path(folder) / "sample"

            def check(stamp, payload):
                file.write_bytes(b"\x1f\x8b\x08\x08" + stamp + b"\x00\x03" + payload)
                return normalized_hash(file)

            self.assertEqual(check(b"1111", b"a"), check(b"2222", b"a"))
            self.assertNotEqual(check(b"1111", b"a"), check(b"1111", b"b"))

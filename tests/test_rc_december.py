import gzip
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import duckdb

from scripts.rc_bluecard import blue_links
from scripts.rc_dec_pack import BLUE, blue_files, link


class December(unittest.TestCase):
    def test_exact_host_and_file(self):
        name = BLUE[-1]
        host = "example.mrf.bcbs.com"
        url = "https://" + host + "/" + name + "?signature=x"
        info = {"description": "Regence BlueShield : BlueCard PPO", "location": url}
        self.assertEqual(blue_links({"in_network_files": [info]}), {host: {name: url}})
        for location in (
            url.replace(host, host + ".example"),
            url.replace("https", "http"),
            url.replace("932", "933"),
        ):
            self.assertFalse(
                blue_links({"in_network_files": [dict(info, location=location)]})
            )
        self.assertFalse(
            blue_links({"in_network_files": [dict(info, description="Other")]})
        )

    def test_split_network_requires_all_parts_on_same_verified_host(self):
        self.assertEqual(blue_files({"a": BLUE}, {"a": BLUE}), sorted(BLUE))
        self.assertEqual(blue_files({"a": BLUE}, {"a": BLUE[1:], "b": BLUE}), BLUE[-1:])
        self.assertEqual(blue_files({"a": BLUE[:3]}, {"a": BLUE}), [])
        self.assertEqual(blue_files({"a": BLUE}, {"b": BLUE}), [])

    def test_never_expand_by_sponsor_or_ein(self):
        nets = [[2, "id1", "PPO", "x"], [5, "id2", "EPO", "y"]]
        plans = [
            ("A", "PPO", "123456789", ["x", "z"]),
            ("A", "EPO", "123456789", ["y"]),
            ("A", "Other", "123456789", ["z"]),
            ("B", "PPO", "000000000", ["x"]),
        ]
        self.assertEqual(
            link(plans, nets),
            [["id1", "id2"], [["A", "EPO", "6789", [1]], ["A", "PPO", "6789", [0]]]],
        )
        with self.assertRaises(ValueError):
            link(plans, nets + nets)


@unittest.skipUnless(
    os.environ.get("RC_INGEST"), "requires the local Rust ingest binary"
)
class Ingest(unittest.TestCase):
    def test_scope(self):
        refs = [
            {"provider_group_id": 1, "provider_groups": [{"npi": [123, 456]}]},
            {"provider_group_id": 2, "provider_groups": [{"npi": [456]}]},
        ]
        blocks = [
            {"provider_references": [1, 2]},
            {"provider_references": [2]},
            {"provider_groups": [{"npi": [123, 789]}]},
        ]
        rates = [
            dict(block, negotiated_prices=[{"negotiated_rate": 42}]) for block in blocks
        ]
        items = [
            {
                "billing_code": "99213",
                "negotiation_arrangement": kind,
                "negotiated_rates": rates,
            }
            for kind in ("ffs", "capitation")
        ]
        with tempfile.TemporaryDirectory(dir="build") as d:
            root = Path(d)
            source = root / "sample.json.gz"
            allowed = root / "ids.txt"
            allowed.write_text("123\n")

            def run(data):
                source.write_bytes(gzip.compress(json.dumps(data).encode()))
                return subprocess.run(
                    [
                        os.environ["RC_INGEST"],
                        "-i",
                        source,
                        "-o",
                        root / "out",
                        "--npi-list",
                        allowed,
                    ],
                    check=False,
                    capture_output=True,
                )

            result = run({"provider_references": refs, "in_network": items})
            self.assertEqual(result.returncode, 0, result.stderr)
            with duckdb.connect() as db:
                self.assertEqual(
                    db.execute(
                        f"select npi from '{root}/out/providers.parquet'"
                    ).fetchall(),
                    [("123",), ("123",)],
                )
                self.assertEqual(
                    db.execute(
                        f"select count(*) from '{root}/out/rates.parquet'"
                    ).fetchone(),
                    (2,),
                )
                self.assertEqual(
                    db.execute(
                        f"select count(*) from '{root}/out/rate_providers.parquet' where provider_group_id=2"
                    ).fetchone(),
                    (0,),
                )
            self.assertIn(
                b"provider references must precede prices",
                run({"in_network": items, "provider_references": refs}).stderr,
            )

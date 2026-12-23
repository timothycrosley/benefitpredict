import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import rc_employers as rc


class EmployerLinks(unittest.TestCase):
    def test_only_group_sponsors(self):
        plan = {
            "plan_id_type": "EIN",
            "plan_market_type": "group",
            "plan_name": "HMO",
            "plan_sponsor_name": "Example",
            "plan_id": "12-3456789",
        }
        self.assertEqual(
            list(rc.group_record(plan, {"x"})), [("Example", "HMO", "123456789", {"x"})]
        )
        for field, value in [
            ("plan_market_type", "individual"),
            ("plan_id_type", "hios"),
        ]:
            self.assertFalse(list(rc.group_record({**plan, field: value}, {"x"})))

    def test_url_matching(self):
        base = "https://d25kgz5rikkq4n.cloudfront.net/sample"
        self.assertEqual(rc.location(base + "?Signature=abc&Expires=123"), base)
        self.assertNotEqual(rc.location(base + "?plan=1"), base)
        self.assertNotEqual(
            rc.location("https://other.example/sample?Signature=x"),
            "https://other.example/sample",
        )

    def test_name_ein_and_source_must_agree(self):
        plan = {
            "planName": "Example PPO",
            "planId": "123456789",
            "planIdType": "ein",
            "planMarketType": "group",
        }
        toc = {
            "kind": "toc",
            "brand": "test",
            "name": "2026-10-01_123-EXAMPLE_index.json.gz",
            "plans": [plan],
        }

        def link(url, **updates):
            return {
                "kind": "in_network",
                "brand": "test",
                "url": url,
                "plans": [{**plan, **updates}],
            }

        rows = [
            toc,
            link("one"),
            link("two"),
            link("three", planId="123456788"),
            link("four", planName="Example HMO"),
            link("other"),
            link("five"),
        ]
        files = {k: k for k in ("one", "two", "three", "four", "five")}
        names = {k: {"Example PPO", "Example HMO"} for k in files}
        names["five"] = set()
        with tempfile.TemporaryDirectory() as tmp, patch.object(rc, "OUT", Path(tmp)):

            def match(items):
                with gzip.open(rc.OUT / "aetna.gz", "wt") as stream:
                    for item in items:
                        print(json.dumps(item), file=stream)
                return list(rc.aetna_records(files, names))

            self.assertEqual(
                match(rows), [("EXAMPLE", "Example PPO", "123456789", {"one", "two"})]
            )
            self.assertFalse(
                match([*rows, {**toc, "name": "2026-10-01_456-OTHER_index.json.gz"}])
            )

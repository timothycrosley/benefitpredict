import csv
import io
import unittest
from collections import defaultdict

from scripts.discovery_musc_full import (
    FIELDS,
    assessment,
    codes,
    conflicts,
    matches,
    report,
    rows_from,
    usage,
)


class KershawFullTest(unittest.TestCase):
    def setUp(self):
        r = [""] * 27
        r[1:3] = ["71046", "HCPCS"]
        r[7:9] = ["facility", "outpatient"]
        r[14:17] = ["Bcbs", "Blueessentials Exchange", "50.42"]
        r[23:26] = ["fee schedule", "25", "75"]
        self.row = r

    def test_exact_product(self):
        self.assertTrue(matches(self.row))
        for name in ["Bluechoice Exchange", "Blueessentials", "Preferred Blue PPO"]:
            self.row[15] = name
            self.assertFalse(matches(self.row))

    def test_usage(self):
        self.assertEqual(
            [usage(v) for v in ("", "0", "1 through 10", "36", "?")],
            ["missing", "zero", "suppressed_positive", "positive", "unknown"],
        )
        self.assertEqual(assessment(self.row), [])
        for i, v in [
            (22, "0"),
            (22, "?"),
            (7, "professional"),
            (11, "00"),
            (18, "formula"),
            (16, "-1"),
            (16, "50.421"),
            (16, "120"),
            (26, "exception"),
            (2, "MS-DRG"),
            (10, "each"),
        ]:
            with self.subTest(i=i, v=v):
                row = self.row.copy()
                row[i] = v
                self.assertTrue(assessment(row))

    def test_other_terms_conflict(self):
        r = self.row.copy()
        r[1:5] = ["001", "APC", "71046", "CPT"]
        r[11] = "TC"
        r[16] = "60"
        r[18] = "conditional"
        r[22] = "0"
        related = defaultdict(list)
        for row in [r, self.row]:
            for code in codes(row):
                related[code].append(row)
        self.assertEqual(
            set(conflicts(self.row, related)),
            {
                "repeated_code",
                "multiple_dollars",
                "different_scope",
                "different_conditions",
                "different_usage",
            },
        )
        stats, audit, out = report(
            [(4, 4, self.row), (5, 5, r)],
            related,
            {"71046"},
            {"71046": ["stem", 2, 5042]},
            {"stem": 2},
        )
        self.assertEqual(out, [])
        self.assertEqual(stats["usage_all"], {"zero": 1, "missing": 1})
        self.assertEqual(len(audit), 2)
        self.assertEqual(stats["sample_reconciliation"]["71046"][1], "held")

    def test_physical_lines(self):
        self.row[0] = "first\nsecond"
        f = io.StringIO(newline="")
        w = csv.writer(f)
        w.writerows(
            [
                ["header"],
                [
                    "Kershaw Medical Center",
                    "2026-04-01",
                    "3.0.0",
                    "Kershaw Medical Center",
                    "1315 Roberts Street, Camden, SC 29020",
                    "1487220307|1306416680",
                    "HTL-0963",
                    "true",
                ],
                FIELDS,
                self.row,
                self.row,
            ]
        )
        f.seek(0)
        self.assertEqual([(a, b) for a, b, r in rows_from(f)], [(4, 5), (6, 7)])


class PayerSeparationTest(unittest.TestCase):
    def test_markets(self):
        from scripts.discovery_musc_full import MARKETS

        for payer, plan, target in [
            ("Absolute Total Care", "Ambetter Exchange", "ambetter"),
            ("UnitedHealthcare", "Marketplace Exchange", "uhc"),
            ("UnitedHealthcare", "All Commercial Plans", None),
            ("Absolute Total Care", "Medicaid Managed Care Plan", None),
            ("Molina", "Exchange", None),
            ("BCBS", "Bluechoice Exchange", None),
        ]:
            row = [""] * 27
            row[14:16] = [payer, plan]
            self.assertEqual(
                [k for k, v in MARKETS.items() if matches(row, v)],
                [] if target is None else [target],
            )

    def test_apc_note_blocks_amount(self):
        row = [""] * 27
        row[1:3] = ["71046", "HCPCS"]
        row[7:9] = ["facility", "outpatient"]
        row[14:17] = ["Absolute Total Care", "Ambetter Exchange", "50.42"]
        row[23:27] = ["fee schedule", "25", "75", "APC"]
        self.assertEqual(assessment(row), ["notes"])

import unittest

from scripts.discovery_acnext_pages import extract
from scripts.discovery_acnext_rx import FLAGS, FOUR, compare, screen


class CaritasTests(unittest.TestCase):
    def test_literal(self):
        a = dict(
            plan_id="p",
            plan_id_type="HIOS-PLAN-ID",
            years=[2027],
            drug_tier="GENERIC",
            **dict.fromkeys(FLAGS, False),
        )
        row = {"rxnorm_id": "9", "drug_name": "Drug", "plans": [a]}

        def audit(rows):
            return screen(rows, {"p"}, FOUR)

        good = audit([row])["eligible"]
        self.assertEqual(good, {"9": [0, "Drug", "GENERIC", False, False, False]})
        self.assertEqual(compare(good, {})["only_four"], ["9"])
        for kind, rows in [
            ("partial", [dict(row, plans=[])]),
            ("duplicate", [dict(row, plans=[a, a])]),
            ("repeated_rx", [row, row]),
            ("missing_tier", [dict(row, plans=[dict(a, drug_tier=None)])]),
            (
                "outside_labels",
                [dict(row, plans=[dict(a, drug_tier="PREFERRED-GENERIC")])],
            ),
            ("missing_flags", [dict(row, plans=[dict(a, step_therapy=1)])]),
        ]:
            self.assertEqual(audit(rows)["held"][kind], ["9"])
            self.assertFalse(audit(rows)["eligible"])

    def test_state_date(self):
        page = "<p>Signature plan, the four-tier formulary applies to you. If you have any other plan, the six-tier formulary applies.</p>\n"
        for name in (
            "jan-1-2027-formulary-update",
            "nc-4-tier-formulary-jan-2027",
            "nc-6-tier-formulary-jan-2027",
        ):
            page += f'<a href="/content/dam/{name}.pdf.coredownload.inline.pdf">January 1, 2027</a>\n'
        self.assertEqual(extract("nc", page)["six"]["line"], 4)
        for wrong in (
            page + page,
            page.replace("2027", "2026"),
            page.replace("nc-6", "sc-6"),
        ):
            with self.assertRaises(ValueError):
                extract("nc", wrong)

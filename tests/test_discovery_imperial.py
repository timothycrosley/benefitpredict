"""Controls for Imperial's carrier evidence."""

import unittest

from scripts import discovery_imperial as tx


class ImperialReview(unittest.TestCase):
    def test_complete_year_and_unique_identifier(self):
        plan = {
            "years": [2027],
            "plan_id": "a",
            "network_tier": "STANDARD",
            "plan_id_type": "HIOS-PLAN-ID",
        }
        row = {"type": "FACILITY", "last_updated_on": "2026-11-10", "plans": [plan]}
        self.assertEqual(tx.tiers(row), {"a": "STANDARD"})
        for records in [
            [plan, plan],
            [{**plan, "years": [2026]}],
            [{**plan, "plan_id_type": "EIN"}],
        ]:
            with self.assertRaises(ValueError):
                tx.tiers({**row, "plans": records})

    def test_stale_preferred_contract(self):
        url = "https://documents.imperialhealthplan.com/www/individual-and-family/CY-2027/texas/"
        pid = "34826TX0030001-01"
        old = tx.SOURCES["currentEoc"]["url"]
        html = f'exchange-tag--on">On Exchange</span> <span class="plan-variant__id">{pid}</span></div><div class="plan-variant__docs"><a href="{url}{pid}"></a><a href="{url}{pid}"></a><a href="{old}"></a></div>'
        self.assertEqual(tx.documents(html)[pid]["eoc_year"], 2026)
        self.assertEqual(tx.documents(html.replace("CY-2027", "CY-2026")), {})
        for invalid in [
            html + html,
            html.replace("tag--on", "tag--off"),
            html.replace(old, tx.SOURCES["eoc"]["url"]),
        ]:
            with self.assertRaises(ValueError):
                tx.documents(invalid)

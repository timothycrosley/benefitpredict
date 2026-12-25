"""Controls for GHP audit."""

import io
import json
import unittest

from scripts.discovery_geisinger import assignments, file_index


class Blob:
    def __init__(self, market="individual"):
        self.market = market

    def open(self, member):
        header = {
            "reporting_entity_name": "GHP_HMO",
            "reporting_entity_type": "GHP - Health Insurance Company",
            "last_updated_on": "2026-11-09",
        }
        entry = {
            "reporting_plans": [
                {
                    "plan_name": "GHP_Individual Exchange",
                    "plan_id": "x",
                    "plan_id_type": "HIOS",
                    "plan_market_type": self.market,
                }
            ],
            "in_network_files": [
                {
                    "location": "https://mrf.thehealthplan.com/content/MRF/"
                    + member[11:25]
                    + "a.json"
                }
            ],
        }
        return io.BytesIO(
            (
                json.dumps(header)[:-1]
                + ', "reporting_structure":[\n'
                + json.dumps(entry)
                + "\n]}"
            ).encode()
        )


class Geisinger(unittest.TestCase):
    def test_individual(self):
        name = "2026-11-09_FINS3_PN_5953_GHP_HMO_index.json"
        self.assertEqual(len(file_index(Blob(), name, {"x"})[1]), 1)
        for obj, ids in [(Blob("group"), {"x"}), (Blob(), {"x", "y"})]:
            with self.assertRaises(ValueError):
                file_index(obj, name, ids)

    def test_new_id_excluded(self):
        plans = {
            "x": {"family": "a", "counties": ["1"]},
            "y": {"family": None, "counties": ["1"]},
        }
        panels = {
            "a": {"prior_basket": {"1": {"x": {"negotiated": 2, "fee schedule": 2}}}}
        }
        one, two = assignments(plans, panels)
        self.assertEqual(one["three"], 0)
        self.assertNotIn("retained_codes", two)

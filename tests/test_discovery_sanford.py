import io
import json
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.discovery_sanford import (
    NETWORK,
    directory_masks,
    groups_by_tier,
    index_files,
    plan_tiers,
    prefix_rows,
)


class TestSanford(unittest.TestCase):
    def test_plan_year_and_tier(self):
        row = {
            "plan_id": "89364ND0090008",
            "years": [2027],
            "plan_id_type": "HIOS-PLAN-ID",
            "network": [{"network_tier": "SHPTRUE"}],
            "marketing_name": "Sanford Individual TRUE sample",
        }
        ids = {row["plan_id"]}
        self.assertEqual(
            plan_tiers([dict(row, years=[2026]), row], ids), {row["plan_id"]: "SHPTRUE"}
        )
        for rows in [
            [],
            [row, row],
            [dict(row, network=[{"network_tier": "SIMPLICITY"}])],
        ]:
            with self.assertRaises(ValueError):
                plan_tiers(rows, ids)

    def test_internal_id_scope(self):
        row = {
            "plan_market_type": "individual",
            "plan_id": "489",
            "plan_id_type": "HIOS",
        }

        def files(plan):
            return index_files(
                [
                    {"reporting_plans": [plan]},
                    {
                        "reporting_plans": [plan, dict(row, plan_market_type="group")],
                        "in_network_files": [{"location": "file5.zip"}],
                    },
                ]
            )

        self.assertEqual(files(row), {"file5.zip": ["489"]})
        with self.assertRaises(ValueError):
            files(dict(row, plan_id="31195SD0080018"))

    def test_partial_reference_and_shared_groups(self):
        header = {
            "version": "2.0.1",
            "last_updated_on": "2026-12-16",
            "reporting_entity_name": "Sanford Health Plan",
        }
        group = {
            "provider_group_id": 3,
            "provider_groups": [{"npi": [1234567890]}],
            "network_name": list(NETWORK.values()),
        }
        payload = (
            json.dumps(header)[:-1]
            + ', "provider_references": ['
            + json.dumps(group)
            + ',{\n\t\t"provider_group_id": 4'
        )
        data = io.BytesIO()
        with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("rates.json", payload)
        result, npis = groups_by_tier(
            prefix_rows(data.getvalue(), "https://example.org/rates.json.zip")
        )
        self.assertEqual(result["complete_references"], 1)
        self.assertEqual(result["network_names_by_group"], {3: list(NETWORK.values())})
        self.assertEqual(npis, {tier: {1234567890} for tier in NETWORK})
        with self.assertRaises(ValueError):
            groups_by_tier([group, group])

    def test_directory_unique_npis_and_conflicts(self):
        plan = {
            "plan_id": "P",
            "years": [2027],
            "plan_id_type": "HIOS-PLAN-ID",
            "network_tier": "SHPTRUE",
        }
        row = {"npi": "1234567890", "plans": [plan]}
        provider, masks, conflicts = directory_masks(
            [
                row,
                row,
                dict(
                    row,
                    npi="1234567891",
                    plans=[
                        dict(plan, years=[2026]),
                        dict(plan, network_tier="SIMPLICITY"),
                    ],
                ),
            ],
            {"P": "SHPTRUE"},
        )
        self.assertEqual(provider, {1234567890: masks["P"]})
        self.assertEqual(conflicts, {"P": 1})

import unittest

from scripts.discovery_nc import ATRIUM, ISSUER, classify, index_links


class TestNC(unittest.TestCase):
    def test_missing_empty_and_failed_sources_are_distinct(self):
        plan = {
            "plan_id": "11512NC0430001",
            "plan_market_type": "individual",
            "issuer_name": ISSUER,
            "plan_id_type": "hios",
        }
        doc = {
            "reporting_entity_name": ISSUER,
            "reporting_structure": [
                {"reporting_plans": [plan], "in_network_files": []},
                {
                    "reporting_plans": [plan | {"plan_market_type": "group"}],
                    "in_network_files": [{"location": "ignore"}],
                },
                {
                    "reporting_plans": [plan | {"plan_id": "11512NC0410001"}],
                    "in_network_files": [{"location": ATRIUM}],
                },
            ],
        }
        links = index_links(doc)
        self.assertEqual(
            classify("11512NC0430001", {"network": "NCN016"}, links),
            "no_in_network_files",
        )
        self.assertEqual(
            classify("11512NC0430002", {"network": "NCN016"}, links), "missing_hios_id"
        )
        self.assertEqual(
            classify("11512NC0410001", {"network": "NCN015"}, links),
            "empty_atrium_gzip",
        )
        doc["reporting_structure"][0]["in_network_files"] = [{"location": "updated"}]
        self.assertEqual(
            classify("11512NC0430001", {"network": "NCN016"}, index_links(doc)),
            "review_new_file",
        )

    def test_wrong_issuer(self):
        with self.assertRaises(ValueError):
            index_links({"reporting_entity_name": "another company"})

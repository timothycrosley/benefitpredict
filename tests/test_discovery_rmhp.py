import unittest

from scripts.discovery_rmhp import ENTITY, finder, links, role_url


class TestRMHP(unittest.TestCase):
    def test_designated_tier(self):
        page = "01/01/2027 - 12/31/2027 uhc.com/xcodocfindmh2027 Designated Network"
        self.assertEqual(
            finder("97879CO0350001", page), "https://uhc.com/xcodocfindmh2027"
        )
        for pid, text in [
            ("97879CO0380001", page),
            ("97879CO0350001", page.replace("Designated", "Other")),
        ]:
            with self.assertRaises(ValueError):
                finder(pid, text)

    def test_file_role(self):
        name = "Amwell-Provider-Network"
        pid = "97879CO0380001"
        row = {
            "reporting_plans": [
                {
                    "plan_name": name,
                    "plan_id": pid,
                    "issuer_name": ENTITY,
                    "plan_id_type": "HIOS",
                    "plan_market_type": "individual",
                }
            ]
        }
        doc = {"reporting_entity_name": ENTITY, "reporting_structure": [row]}
        self.assertEqual(links(doc)[pid][name], "empty")
        row["in_network_files"] = [{"location": role_url(name)}]
        self.assertEqual(links(doc)[pid][name], "linked")
        row["in_network_files"] = [{"location": role_url("Colorado-Provider-Network")}]
        with self.assertRaises(ValueError):
            links(doc)

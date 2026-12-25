import unittest

from scripts.discovery_centene_titles import classify
from scripts.discovery_ga_reach import intersect


class Evidence(unittest.TestCase):
    def test_service_area_requires_all_sources(self):
        s = {
            "business_name_match": True,
            "other_directory_address": False,
            "ccn": "117080",
            "single": {"30041": "13117", "30008": "13067", "30043": "13135"},
        }
        area = {"13117", "13067"}
        self.assertEqual(intersect(s, area), {"13117": ["30041"]})
        for k in ["other_directory_address", "business_name_match"]:
            self.assertEqual(intersect({**s, k: not s[k]}, area), {})
        self.assertEqual(intersect({**s, "ccn": "unmapped"}, area), {})

    def test_ambiguous_or_conflicting(self):
        pid = "12345TX0010001"
        key = pid[:10], "Bronze $0"
        refs = {key: [{"files": ["test"]}]}

        def result(ids, filing="Bronze 0"):
            return classify(pid, key[1], filing, refs, {key: ids})

        self.assertEqual(result([pid]), "product and title only")
        self.assertEqual(result([pid, "second"]), "ambiguous")
        self.assertEqual(result([pid], "Bronze 15"), "filing conflict")
        refs[key][0]["files"].append("other")
        self.assertEqual(result([pid]), "route conflict")
        refs.clear()
        self.assertEqual(result([pid]), "missing")

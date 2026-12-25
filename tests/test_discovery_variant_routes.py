import unittest

from scripts.discovery_variant_routes import conflicts
from scripts.discovery_vision_overlap import compare


class TestVariants(unittest.TestCase):
    def test_group_ignored(self):
        m = {
            "inputs": {
                "a": {
                    "rows": [
                        {
                            "plan": "12345XX0010001" + v,
                            "link_set": k,
                            "kind": "HIOS",
                            "market": t,
                        }
                        for v, k, t in [
                            ("00", "a", "Individual"),
                            ("01", "b", "group"),
                            ("06", "b", "individual"),
                        ]
                    ]
                }
            },
            "link_sets": {"a": ["A"], "b": ["A", "B"]},
        }
        [row] = conflicts(m)
        self.assertIsNone(row["anchor"])
        m["inputs"]["a"]["rows"][1]["market"] = "individual"
        [row] = conflicts(m)
        self.assertEqual(row["variants"]["00"]["missing"], ["B"])

    def test_multiple_schedules(self):
        n = "1000000001"
        a = {"92004": {n: {("npi", n, 30)}}}
        b = {"92004": {n: {("npi", n, 30), ("npi", n, 31)}}}
        self.assertEqual(compare(a, b)["92004"]["other_terms"], 1)
        self.assertEqual(compare(b, a)["92004"]["same_biller_candidates"], 0)

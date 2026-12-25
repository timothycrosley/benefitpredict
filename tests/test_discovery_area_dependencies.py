import unittest

from scripts.discovery_area_dependencies import expansion


class AreaDependencies(unittest.TestCase):
    def test_issuer_required(self):
        plans = {
            p: {"issuer": p, "network": "PAN001", "service_area": "PAS001"}
            for p in ("15983", "19702")
        }
        areas = {"15983": {"42001": ""}, "19702": {"42003": ""}}
        unsafe = expansion("network service_area", plans, areas)
        self.assertEqual(unsafe["hypothetical_extra_pairs"], 2)
        self.assertEqual(
            unsafe["issuer_collisions"], {"PAN001/PAS001": ["15983", "19702"]}
        )
        self.assertEqual(
            expansion("issuer service_area", plans, areas)["hypothetical_extra_pairs"],
            0,
        )

    def test_reused_area_different_zip(self):
        plans = {p: {"issuer": "33709", "service_area": "PAS002"} for p in ("a", "b")}
        with self.assertRaisesRegex(ValueError, "ZIP disagreement"):
            expansion(
                "issuer service_area",
                plans,
                {"a": {"42027": "16666"}, "b": {"42027": "16801"}},
            )

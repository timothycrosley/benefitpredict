import unittest

from scripts.discovery_rx_exact import FLAGS, audit


class TestRX(unittest.TestCase):
    def test_strict(self):
        a = dict.fromkeys(FLAGS, False)
        a.update(
            plan_id="A",
            plan_id_type="HIOS-PLAN-ID",
            years=[2026, 2027],
            drug_tier="GENERIC",
        )
        b = dict(a, plan_id="B")

        def check(links):
            return audit(
                [{"plans": links, "drug_name": "Example", "rxnorm_id": "123"}],
                {"A", "B"},
            )["retained"]

        self.assertEqual(check([a, b, dict(a, years=[2026])]), 1)
        for patch in (
            {"years": [2026]},
            {"years": ["2027"]},
            {"plan_id": "B-01"},
            {"drug_tier": "MEDICAL-SERVICE-DRUGS"},
            {"prior_authorization": 1},
            {"quantity_limit": True},
            {"drug_tier": "SPECIALTY"},
        ):
            self.assertEqual(check([a, b | patch]), 0)
        self.assertEqual(check([a, a, b]), 0)

        missing = {k: v for k, v in b.items() if k != "drug_tier"}
        d = audit(
            [{"plans": [a, missing], "drug_name": "Example", "rxnorm_id": "123"}],
            {"A", "B"},
        )
        self.assertEqual(d["retained"], 0)
        self.assertEqual(set(d["publisher_terms"]["123"]), {"A"})
        self.assertEqual(d["per_parent"]["B"]["omitted_tier"], 1)
        self.assertEqual(
            check(
                [
                    a | {"drug_tier": "MEDICAL-SERVICE-DRUGS"},
                    b | {"drug_tier": "MEDICAL-SERVICE-DRUGS"},
                ]
            ),
            0,
        )

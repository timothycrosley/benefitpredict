import unittest

from scripts import marketplace_in_competing as check


def term(**changes):
    return {
        "billing_code": "99213",
        "billing_code_type": "CPT",
        "billing_class": "professional",
        "modifiers": "",
        "setting": "outpatient",
        "negotiation_arrangement": "ffs",
        "negotiated_type": "fee schedule",
        "service_codes": "11",
        "expiration_date": "9999-12-31",
        "negotiated_rate": 101.12,
        **changes,
    }


class Indiana(unittest.TestCase):
    def test_partition(self):
        pair, render, bill = check.groups_for(
            [
                (1, "a", "b", "npi", ""),
                (2, "a", "b", "npi", ""),
                (3, "c", "b", "npi", ""),
                (4, "a", "d", "npi", ""),
                (5, "a", "b", "ein", ""),
            ]
        )
        self.assertEqual(pair["a", "b"], {1, 2})
        self.assertEqual(render["a"], {1, 2, 4, 5})
        self.assertEqual(bill["b"], {1, 2, 3, 5})
        rates = {
            1: [term()],
            2: [term(modifiers="25", negotiated_rate=10)],
            3: [term(negotiated_rate=12)],
        }
        self.assertEqual(
            check.exact_conflicts(rates, pair["a", "b"], {"11"}, 10112), []
        )
        self.assertEqual(
            check.status(check.alternatives(rates, bill["b"], {"11"}, 10112)),
            "conflict",
        )

    def test_place_and_payment_scope(self):
        rates = {
            1: [term()],
            2: [
                term(service_codes="22"),
                term(service_codes="11,24", setting="both"),
                term(setting="inpatient"),
                term(modifiers="TC"),
                term(billing_code_type="HCPCS"),
                term(negotiated_type="percentage"),
                term(service_codes=None),
            ],
        }
        self.assertEqual(
            check.exact_conflicts(rates, {1, 2}, {"11"}, 9000),
            [rates[1][0], rates[2][1]],
        )
        self.assertEqual(
            check.classify(term(negotiated_rate=101.12001), {"11"}, 10112), "ambiguous"
        )
        self.assertEqual(
            check.classify(term(billing_class="institutional"), {"11"}, 9000),
            "institutional",
        )

    def test_alternative_witness(self):
        links = {
            ("one", "a", "code", "practice"): [("clear",), ("conflict",)],
            ("one", "a", "code", "backup"): [("clear",)],
        }
        summary = check.summarize(links, 0)
        self.assertEqual(summary["mixed_witnesses"], 1)
        self.assertEqual(summary["lost_units"], 0)
        self.assertEqual(summary["held_links"], 1)

import unittest
from collections import defaultdict

from scripts.discovery_medmo import LABEL, classify


class MedmoTest(unittest.TestCase):
    def setUp(self):
        self.row = defaultdict(
            str,
            {
                "payer_name": LABEL,
                "plan_name": "Exchange",
                "billing_class": "Facility",
                "setting": "Inpatient",
                "code|1": "807",
                "code|1|type": "MS-DRG",
                "standard_charge|methodology": "Case Rate",
                "standard_charge|negotiated_dollar": "12.34",
                "standard_charge|negotiated_algorithm": "Can be subject to stoploss provisions",
                "footnote": "Can be subject to stoploss provisions",
                "count": "1 through 10",
                "median_amount": "10",
                "10th_percentile": "10",
                "90th_percentile": "10",
            },
        )

    def test_admission_terms(self):
        self.assertEqual(classify(self.row), "conditional admission")
        self.assertEqual(classify(self.row | {"count": "0"}), "no remits")
        self.assertEqual(classify(self.row | {"modifiers": "TC"}), "other conditions")
        self.assertEqual(
            classify(self.row | {"plan_name": "Commercial"}),
            "different payer or market",
        )
        with self.assertRaises(ValueError):
            classify(self.row | {"footnote": ""})

    def test_outpatient(self):
        self.row.update(
            {
                "setting": "Outpatient",
                "code|1": "99214",
                "code|1|type": "HCPCS",
                "code|3": "99214",
                "code|3|type": "HCPCS",
                "standard_charge|methodology": "Fee Schedule",
                "standard_charge|negotiated_algorithm": "",
                "footnote": "Can be subject to lesser of provisions",
                "additional_generic_notes": "Per Service Unit Rate",
            }
        )
        self.assertEqual(classify(self.row), "conditional outpatient")
        self.assertEqual(classify(self.row | {"code|1": "D1110"}), "out of scope")
        self.assertEqual(
            classify(self.row | {"standard_charge|negotiated_dollar": "0.01"}),
            "outside limits",
        )

import unittest

from scripts.discovery_va_tiered import NETWORK, check_scope, public_form


class Tiered(unittest.TestCase):
    def test_fairfax(self):
        row = {
            "county": "51059",
            "partial": "1",
            "zips": "20120 20121",
            "network": "VAN002",
            "service_area": "VAS004",
            "rating_area": "10",
        }
        issuer = {"51059": ["20120", "20121"]}
        check_scope(row, issuer)
        for change in (
            {"partial": "0"},
            {"zips": "20120"},
            {"network": "VAN001"},
            {"service_area": "VAS003"},
            {"rating_area": "8"},
        ):
            with self.assertRaises(ValueError):
                check_scope(row | change, issuer)

    def test_public_form(self):
        r = {
            "language": "English",
            "contractCode": "0HAX",
            "planName": "example",
            "excngPlnId": "On",
            "state": "VA",
            "marketUnit": "Individual",
            "planType": "HMO",
            "coveragePeriod": "01/01/2027 - 12/31/2027",
            "networkID": NETWORK,
            "sbcId": "test",
        }
        self.assertEqual(public_form([r], "example", "0HAX"), "test")
        for values in (
            [r, r],
            [r | {"excngPlnId": "Off"}],
            [r | {"networkID": "Pathway X Tiered Hospital"}],
        ):
            with self.assertRaises(ValueError):
                public_form(values, "example", "0HAX")

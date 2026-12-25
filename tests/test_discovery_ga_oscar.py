import unittest

from scripts.discovery_ga_oscar import locations, market


class OscarGeorgiaTest(unittest.TestCase):
    def test_partial(self):
        self.assertEqual(
            locations({"PartialCounty": "Yes", "ZipCodes": "30045,30044"}),
            ["30044", "30045"],
        )
        self.assertEqual(locations({"PartialCounty": "No", "ZipCodes": ""}), [])
        for partial, codes in [
            ("No", "30045"),
            ("Yes", ""),
            ("Yes", "30045,30045"),
            ("Yes", "3004"),
        ]:
            with self.assertRaises(ValueError):
                locations({"PartialCounty": partial, "ZipCodes": codes})

    def test_exchange(self):
        form = "<h3>Clásico</h3><p>On Exchange Summary of Benefits and Coverage (SBC)</p><a href='sbc.pdf'>"
        self.assertEqual(market(form, "sbc.pdf"), "Clasico")
        with self.assertRaises(ValueError):
            market(form.replace("On Exchange", "Off Exchange"), "sbc.pdf")
        with self.assertRaises(ValueError):
            market(form, "other.pdf")

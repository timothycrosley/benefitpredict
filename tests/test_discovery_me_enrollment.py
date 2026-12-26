import unittest

from scripts.discovery_me_enrollment import footer

PAGE = """Coverage Period: 01/01/2027 - 12/31/2027
www.harvardpilgrim.org/public/eoc?pdid=PD0000202869&year=2027
MD0000201883, RX0000201477, VS0000201302
Form No: 3067 _IND_96667ME0310171-01"""


class MaineFooter(unittest.TestCase):
    def test_direct(self):
        r = footer(PAGE, "-01")
        self.assertEqual(r["variant"], "96667ME0310171-01")
        self.assertEqual(r["pd"], "PD0000202869")
        self.assertEqual(r["rx"], "RX0000201477")

    def test_no_transfer(self):
        with self.assertRaisesRegex(ValueError, "Variant mismatch"):
            footer(PAGE, "-03")
        with self.assertRaisesRegex(ValueError, "Variant mismatch"):
            footer(PAGE + " " + PAGE, "-01")

    def test_year(self):
        with self.assertRaises(ValueError):
            footer(PAGE.replace("year=2027", "year=2026"), "-01")
        with self.assertRaisesRegex(ValueError, "Wrong year"):
            footer(PAGE.replace("12/31/2027", "12/31/2026"), "-01")

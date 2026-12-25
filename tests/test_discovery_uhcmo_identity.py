import unittest

from scripts.discovery_uhcmo_identity import norm, street


class MissouriIdentity(unittest.TestCase):
    def test_street_scope(self):
        self.assertEqual(
            street("100 NE SAINT LUKES BLVD"), street("100 N E SAINT LUKE'S BOULEVARD")
        )
        self.assertEqual(street("1 CHILDRENS PL"), street("ONE CHILDRENS PLACE"))
        self.assertNotEqual(
            street("130 E LOCKLING ST"), street("130 EAST LOCKLING AVE")
        )
        self.assertNotEqual(
            street("2799 N WASHINGTON"), street("2799 NORTH WASHINGTON STREET")
        )
        self.assertNotEqual(
            street("615 S NEW BALLAS RD"), street("615 NEW BALLAS ROAD")
        )

    def test_name_scope(self):
        self.assertEqual(
            norm("Saint Luke's East Hospital"), norm("ST LUKES EAST HOSPITAL")
        )
        self.assertNotEqual(
            norm("Mercy McAuley Clinic"), norm("Mercy Hospital Washington")
        )

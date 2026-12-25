import unittest

from scripts.discovery_tx_offices import key, project_rhc


class TestOffices(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(
            key("1200 Carl Ramert Dr", "Suite D", "77995"),
            key("1200 CARL RAMERT DR STE D", "", "77995"),
        )
        self.assertEqual(
            key("409 Glenwood St", "500", "76043"),
            key("409 Glenwood St", "Ste 500", "76043"),
        )
        self.assertNotEqual(
            key("97 Hitchin Post", "", "78624"),
            key("97 Hitchin Post Trail", "", "78624"),
        )

    def test_state_page(self):
        rows = project_rhc(
            "1 1234567890 CLINIC  123 ST   CITY  77979 DATE\f2 1234567891 OTHER  77964 DATE"
        )
        self.assertEqual(rows["1234567891"][0], 2)
        with self.assertRaises(ValueError):
            project_rhc(
                "1 1234567890 CLINIC 77979 DATE\n2 1234567890 CLINIC 77964 DATE"
            )

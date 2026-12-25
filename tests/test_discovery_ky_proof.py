import unittest

from scripts.discovery_ky_proof import FULL, HELD, check_scope, partitions


class KentuckyProof(unittest.TestCase):
    def test_issuer_and_transition(self):
        table = {
            "both": ["b"],
            "anthem_only": ["a"],
            "pathway_only": ["b"],
            "pathway_plus_transition": ["a"],
        }
        parts = partitions(table, {"a": "1", "b": "2"})
        self.assertEqual(
            check_scope("36239", "KYN001", "KYS003", {"1", "2"}, parts), FULL
        )
        self.assertEqual(check_scope("72001", "KYN001", "KYS001", {"2"}, parts), FULL)
        self.assertEqual(check_scope("36239", "KYN002", "KYS004", {"1"}, parts), HELD)
        with self.assertRaises(ValueError):
            check_scope("72001", "KYN001", "KYS003", {"1", "2"}, parts)
        with self.assertRaises(ValueError):
            check_scope("36239", "KYN006", "KYS003", {"2"}, parts)
        with self.assertRaises(ValueError):
            partitions({**table, "both": ["a", "b"]}, {"a": "1", "b": "2"})

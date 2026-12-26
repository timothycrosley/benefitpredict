import unittest

from scripts.discovery_aspirus import OBSERVED, bind


class TestAspirus(unittest.TestCase):
    def test_products(self):
        self.assertEqual(
            sum(len(v) for k, v in OBSERVED.items() if k.startswith("86584")), 13
        )
        self.assertEqual(
            set(OBSERVED["86584WI001"]) - set(OBSERVED["86584WI002"]), {9023}
        )
        self.assertTrue(set(OBSERVED["19541MN001"]).isdisjoint(OBSERVED["86584WI001"]))

    def test_scope(self):
        plan = "86584WI0010001"
        row = ("WI", plan, plan, "55001", "Signature", 0)
        self.assertEqual(bind([row])[plan]["empty"], ["55001"])
        for i, x in [
            (0, "MN"),
            (1, "86584WI0030001"),
            (2, plan + "-01"),
            (3, "27031"),
            (4, "Autograph"),
        ]:
            with self.assertRaises(ValueError):
                bind([(*row[:i], x, *row[i + 1 :])])
        with self.assertRaises(ValueError):
            bind([row, row])

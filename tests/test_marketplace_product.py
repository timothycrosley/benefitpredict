import unittest

from scripts.marketplace_product import product_file


def group(product="70893GA001", urls=("a",), market="individual", kind="hios"):
    return {
        "reporting_plans": [
            {"plan_id": product, "plan_id_type": kind, "plan_market_type": market}
        ],
        "in_network_files": [{"location": url} for url in urls],
    }


class ProductEvidence(unittest.TestCase):
    def match(self, *groups):
        return product_file({"reporting_structure": groups}, "70893GA001")

    def test_matching_product_with_repeated_url(self):
        self.assertEqual(self.match(group(), group(), group("70893GA003", ("b",))), "a")

    def test_no_issuer_or_plan_prefix_fallback(self):
        self.assertIsNone(self.match(group("70893GA003"), group("70893GA0010006")))

    def test_market_and_identifier_type(self):
        self.assertIsNone(self.match(group(market="group"), group(kind="ein")))

    def test_reject_incomplete_and_conflicting_groups(self):
        self.assertIsNone(self.match(group(), group(urls=())))
        self.assertIsNone(self.match(group(urls=("a", "b"))))
        self.assertIsNone(self.match(group(), group(urls=("b",))))

    def test_segment_excludes_other_benefits(self):
        medical = group()
        medical["reporting_plans"][0]["plan_name"] = "Texas-Provider-Network"
        vision = group(urls=("vision",))
        vision["reporting_plans"][0]["plan_name"] = "UHC-Embedded-Vision"
        index = {"reporting_structure": [medical, vision]}
        self.assertEqual(
            product_file(index, "70893GA001", "Texas-Provider-Network"), "a"
        )
        medical["in_network_files"] = []
        self.assertIsNone(product_file(index, "70893GA001", "Texas-Provider-Network"))

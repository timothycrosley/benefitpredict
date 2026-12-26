import unittest

from scripts.discovery_hphc import grid, link


class TestHarvardPilgrim(unittest.TestCase):
    header = "2027 Maine Plan Offerings\nOn Marketplace Plans\n"
    title = "Sample HMO"
    base = "96667ME0310171"
    pair = "MD0000201883, RX0000201477"

    def setUp(self):
        title, base = self.title, self.base
        self.doc = {
            "name": title,
            "section": "HMO - On EXCHANGE without dental",
            "medical": "MD0000201883",
            "rx": "RX0000201477",
            "sbc": "test",
        }
        self.standards = [{"name": title, "source": "test", "variant": "standard"}]
        self.filings = {base: {"name": title, "sbc_by_title": "test"}}

    def test_tier_row_and_exact_document(self):
        index = grid(f"{self.header}{self.pair}\nPreferred\n{self.base}-01\n")
        self.assertEqual(
            link(index, [self.doc], self.standards, self.filings)[self.base + "-01"][
                "sbc"
            ],
            "test",
        )

    def test_reject_missing_or_reused_id(self):
        for tail in [
            self.pair,
            self.base + "-01",
            self.pair + " 33653ME0560006-01",
            f"{self.pair} {self.base}-01 {self.pair} {self.base}-04",
        ]:
            with self.assertRaises(ValueError):
                grid(self.header + tail)

    def test_never_join_title_alone(self):
        index = grid(f"{self.header}{self.pair} {self.base}-01")
        with self.assertRaises(KeyError):
            link(
                index, [dict(self.doc, rx="RX0000201499")], self.standards, self.filings
            )
        with self.assertRaises(ValueError):
            link(
                index,
                [dict(self.doc, section="HMO - Off EXCHANGE with dental")],
                self.standards,
                self.filings,
            )

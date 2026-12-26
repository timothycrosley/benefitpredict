from unittest import TestCase

from scripts.discovery_oscar_peers import split_pair


class PeerScope(TestCase):
    def test_separate(self):
        self.assertTrue(split_pair(["01,11,12", "19,22"]))

    def test_competition(self):
        for candidate in ("11,22", "12,22", None, "", "1", "11"):
            self.assertFalse(split_pair(["01,11,12", candidate]))
        self.assertFalse(split_pair(["01", "22"]))
        self.assertFalse(split_pair(["11", "01", "22"]))

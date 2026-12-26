import unittest

from scripts.discovery_nh_pages import SANITIZED, links


class TestPages(unittest.TestCase):
    def test_scrubbed(self):
        urls = [SANITIZED + "?page=" + str(i) for i in range(1, 5)]
        self.assertEqual(links(urls), links(urls[::-1]))
        for changed in [
            urls[1:],
            urls + urls[:1],
            urls[:3] + ["https://example.org/?page=4"],
        ]:
            with self.assertRaises(ValueError):
                links(changed)

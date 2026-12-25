import unittest

from scripts.discovery_va_kp import GOLD, compare, postal


class Kaiser(unittest.TestCase):
    def test_retain_partial_zip_and_gold_hold(self):
        row = {
            "hios_id": GOLD,
            "county": "51109",
            "partial": "1",
            "zips": "23024 23117",
        }
        result = compare(row, {"51109": {"23024", "23117"}}, {"23024", "23117"}, set())
        assert result["address_required"] == ["23117"]
        assert result["brochure_conflict"]
        assert result["issuer_scope"] == "state"

    def test_require_exact_county_agreement(self):
        row = {"hios_id": GOLD, "county": "51061", "partial": "1", "zips": "20115"}
        with self.assertRaisesRegex(ValueError, "Fauquier mismatch"):
            compare(row, {"51061": {"20115"}}, {"20115"}, {"20115", "20116"})
        with self.assertRaisesRegex(ValueError, "ZIP disagreement"):
            compare(row, {"51061": {"20116"}}, {"20115"}, {"20115"})

    def test_postal_range_and_exceptions(self):
        assert postal(
            "20134–37† Portions of ZIP code not in service area: 20135, 22960, and 23117"
        ) == {"20134", "20135", "20136", "20137"}
        with self.assertRaisesRegex(ValueError, "Changed restrictions"):
            postal("20134–37")

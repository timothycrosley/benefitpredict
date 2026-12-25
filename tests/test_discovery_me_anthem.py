"""Maine exchange and Off MP Twin must remain distinct."""

import unittest

from scripts.discovery_me_anthem import ON_EXCHANGE, check_certificate, listing_code


class Exchange(unittest.TestCase):
    def test_triplet(self):
        title = ON_EXCHANGE["0AGB"]
        ids = ["48396ME0710071", "48396ME0710080", "48396ME0710081"]
        text = f"""CERTIFICATE OF COVERAGE {title}
            HIOS Plan ID: {" ".join(p + "-01" for p in ids)}
            Maine HMO Tiered Options
            Be determined by the Exchange to be a Qualified Individual
            Be a resident of the State of Maine
            Reside in the service area applicable to this Certificate."""
        check_certificate(text, title, ids)
        for changed in [
            text.replace("-01", "-00", 1),
            text.replace(" X", ""),
            text.replace(ids[0], ids[1]),
            text + " Off MP Twin",
            text + " Counties included",
            text + " County restricted",
            text.replace("Maine HMO", "Statewide HMO"),
        ]:
            with self.assertRaises(ValueError):
                check_certificate(changed, title, ids)

    def test_issuer_title_and_code(self):
        pid = "48396ME0710071"
        plan = {
            "plan_id": pid,
            "marketing_name": ON_EXCHANGE["0AGB"],
            "years": [2027],
            "plan_id_type": "HIOS-PLAN-ID",
            "last_updated_on": "2026-12-12",
            "summary_url": "http://www.sbc.anthem.com/dps/ccd0AGB",
            "network": [
                {"network_tier": "PARTICIPATING-TIERONE"},
                {"network_tier": "PARTICIPATING-TIERTWO"},
            ],
        }
        filing = {
            "hios_id": pid,
            "name": plan["marketing_name"],
            "submission": "URR-48396ME-2027-10",
        }
        parent = {
            "hios_id": pid,
            "name": "Anthem Bronze Tiered 8000 HSA, Off MP Twin",
            "network": "MEN002",
            "exchange": "Both",
            "year": "2027",
            "published": "Yes",
        }
        self.assertEqual(listing_code(plan, filing, parent), "0AGB")
        for delta in [
            {"years": [2026]},
            {"summary_url": plan["summary_url"].replace("0AGB", "025L")},
            {"network": plan["network"][:1]},
            {"marketing_name": parent["name"]},
        ]:
            with self.assertRaises(ValueError):
                listing_code(plan | delta, filing, parent)
        with self.assertRaises(ValueError):
            listing_code(plan, filing, parent | {"exchange": "Off the Exchange"})

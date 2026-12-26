"""Fail closed on exchange tier, year, NPI, and hospital location."""

import io
import json
import unittest

from scripts.discovery_uhchosp import TIERS, carrier, matches

PID = "69461AL0110001"
SITE = {"npi1": ("01001", "000000", "36003", "Example", "10 Main Street")}
PLANS = {PID: {"counties": ["01001"]}}
IDENTITY = {"plan_id": PID, "plan_id_type": "HIOS-PLAN-ID", "years": [2027]}


class CarrierTests(unittest.TestCase):
    def test_carrier_rejects_multiple_tiers_and_duplicate_plans(self):
        p = {
            **IDENTITY,
            "network": [{"network_tier": TIERS}],
            "summary_url": f"https://example.org/sbc.{PID}-01.en.2027.pdf",
        }
        assert carrier([p, {**p, "years": [2026]}], "AL") == {PID: p}
        with self.assertRaises(ValueError):
            carrier([p, p], "AL")
        with self.assertRaises(ValueError):
            carrier(
                [{**p, "network": [*p["network"], {"network_tier": "PREFERRED"}]}], "AL"
            )


def directory(**kw):
    return {
        "npi": "npi1",
        "type": "FACILITY",
        "facility_type": ["ACUTE CARE HOSPITAL"],
        "facility_name": "Example",
        "addresses": [
            {"state": "AL", "zip": "36003", "city": "Example", "address": "10 Main St"}
        ],
        "last_updated_on": "2026-12-15",
        "plans": [{**IDENTITY, "network_tier": TIERS}],
        **kw,
    }


def load(*rows):
    return matches(io.BytesIO(json.dumps(rows).encode()), "AL", SITE, PLANS)


class DirectoryTests(unittest.TestCase):
    def test_direct_hospital_ignores_aliases_and_collapses_repetition(self):
        p = directory()
        found = load(p, p)
        assert list(found) == [("npi1", PID, "01001")]
        assert len(next(iter(found.values()))) == 1
        other = directory()
        other["addresses"][0]["address_2"] = "Suite A"
        assert not load(
            other, directory(npi="npi2"), directory(facility_type=["SURGERY CENTER"])
        )

    def test_provider_requires_satisfying_tier_year_and_location(self):
        p = directory()
        p["plans"][0]["years"] = [2026]
        assert not load(p)
        p = directory()
        p["addresses"][0]["city"] = "Other"
        assert not load(p)
        with self.assertRaises(ValueError):
            load(directory(plans=[{**IDENTITY, "network_tier": "PREFERRED"}]))

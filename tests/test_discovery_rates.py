"""No network, imported data or database required for the review checks."""

import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

from scripts.discovery_continuity import centene_files, previous
from scripts.discovery_rates import AGES, DATES, PREFIX, cents, complete, parse, scan

PID = "12345VA0010001"


def line(**overrides):
    fields = [
        PID,
        *DATES,
        "21",
        "No Preference",
        "Rating Area 2",
        "103.07",
        "",
        *([""] * 7),
        "12345",
        "Individual",
    ]
    for pos, value in overrides.items():
        fields[int(pos)] = value
    return ("|".join(fields) + "\n").encode()


class RateTests(unittest.TestCase):
    def test_exact_cents_and_tobacco(self):
        self.assertEqual(cents("89.1"), 8910)
        self.assertEqual(
            parse(line()), ((PID, "2", "21"), (10307, None, "No Preference"))
        )
        tobacco = {"4": "Tobacco User/Non-Tobacco User", "7": "111.11"}
        self.assertEqual(parse(line(**tobacco))[1][1], 11111)
        for invalid in ("$5", "3.141", "1e3", "-0.01", ""):
            with self.assertRaises(ValueError):
                cents(invalid)

    def test_inconsistent_or_out_of_scope(self):
        for k, v in [
            (1, "2026-01-01"),
            (2, "2027-03-31"),
            (3, "14"),
            (4, "Tobacco User/Non-Tobacco User"),
            (5, "02"),
            (6, "0"),
            (7, "104"),
            (8, "50"),
            (15, "54321"),
            (16, "Small Group"),
        ]:
            with self.subTest(field=k), self.assertRaises(ValueError):
                parse(line(**{str(k): v}))

    def test_incomplete_and_mixed_schedules_held(self):
        rows = {(PID, "2", age): (999, None, "No Preference", "source") for age in AGES}
        held = Counter()
        self.assertEqual(len(list(complete(rows, set(), held))), 51)
        self.assertFalse(list(complete(rows, {PID}, held)))
        rows[PID, "2", "21"] = (999, 1099, "Tobacco User/Non-Tobacco User", "source")
        self.assertFalse(list(complete(rows, set(), held)))
        del rows[PID, "2", "21"]
        self.assertFalse(list(complete(rows, set(), held)))
        self.assertEqual(held.total(), 2)

    def test_conflicting_source_quarantines_whole_plan(self):
        name = PREFIX + "1_20261020"
        stub = SimpleNamespace(
            namelist=lambda: ["RBIS.control.txt", name + ".zip"],
            getinfo=lambda n: SimpleNamespace(header_offset=0),
            read=lambda n: ("Filename\tRecords\n" + name + ".dat\t3\n").encode(),
        )
        header = b"Plan ID|Rate Effective Date|Rate Expiration Date|Age|Tobacco|Rating Area ID|Individual Rate|Individual Tobacco Rate||||||||HIOS Issuer ID|Market Coverage\n"
        with patch(
            "scripts.discovery_rates.member",
            return_value=iter([header, line(), line(), line(**{"6": "999.99"})]),
        ):
            data, bad, held, duplicates, shards = scan(stub, [PID])
        self.assertEqual(bad, {PID})
        self.assertEqual(
            (len(data), held.total(), duplicates.total(), sum(shards.values())),
            (1, 1, 1, 3),
        )


class RouteTests(unittest.TestCase):
    def test_product_scope(self):
        plan = {
            "plan_id_type": "hios",
            "plan_market_type": "individual",
            "plan_id": "15983PA001",
        }

        def group(p, url):
            return {"reporting_plans": [p], "in_network_files": [{"location": url}]}

        group1 = group(plan, "state")
        index = {
            "reporting_structure": [
                group1,
                group(dict(plan, plan_market_type="group"), "other"),
            ]
        }
        self.assertEqual(centene_files(index), {"15983PA001": "state"})
        index["reporting_structure"].append(group(plan, "different"))
        with self.assertRaises(ValueError):
            centene_files(index)

    def test_zip_or_identity_change_does_not_continue(self):
        a = {
            "hios_id": PID,
            "issuer": "12345",
            "network": "VAN001",
            "county": "51059",
            "zips": "20121",
            "service_area": "VAS001",
        }
        row = {
            "PLAN ID": PID + "-01",
            "HIOS PRODUCT ID": PID[:10],
            "ISSUER ID": "12345",
            "NETWORK ID": "VAN001",
            "PLAN TYPE": "HMO",
            "SERVICE AREA ID": "VAS001",
        }
        history = (
            {PID: row},
            {
                ("12345", "VAN001"): {"NETWORK NAME": "A"},
                ("99999", "VAN001"): {"NETWORK NAME": "B"},
            },
            {("12345", "VAS001", "51059"): ["20121"]},
        )

        def match(**changes):
            return previous(dict(a, **changes), {"plan_type": "HMO"}, history)

        self.assertEqual(match(), ("A", "same plan network area and ZIPs"))
        self.assertEqual(match(zips="")[1], "ZIP change")
        self.assertEqual(match(issuer="99999")[1], "identity conflict")
        self.assertEqual(match(county="51001")[1], "added county")
        self.assertEqual(match(service_area="VAS003")[1], "area ID change")
        self.assertEqual(match(hios_id=PID[:-1] + "2")[1], "new plan")

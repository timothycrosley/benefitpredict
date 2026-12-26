"""Offline regression cases for the Oscar, Virginia and UPMC discovery reviews."""

import unittest
from decimal import Decimal

from scripts.discovery_upmc import check_perry, covered, index_routes, plan_changes
from scripts.discovery_va import (
    FORMS,
    TIC,
    area_counties,
    limits,
    match_designs,
    medical_file,
    sbc_links,
)
from scripts.discovery_va_audit import AGES, load_schedules, residuals
from scripts.discovery_va_routes import index_urls


class OscarTest(unittest.TestCase):
    pid = "25922VA0010001"

    def link(self, variant, name):
        url = f"{FORMS}VA/sbc/2027_{self.pid}{variant}.pdf"
        return f'<h3>{name}</h3><a href="{url}">SBC</a>'

    def test_base_and_csr(self):
        source = self.link("00", "Other") + self.link("01", "A &amp; B")
        for variant, level in (("04", "250"), ("05", "200"), ("06", "150")):
            source += self.link(variant, "A &amp; B CSR " + level)
        links = sbc_links(source, "VA")
        columns = [{"name": name, "area": "Oscar Virginia"} for name in links]
        designs = match_designs(columns, links, {self.pid: {"metal": "Silver"}})
        self.assertEqual(
            set(designs), {self.pid + "-" + v for v in ("01", "04", "05", "06")}
        )
        self.assertEqual(designs[self.pid + "-01"]["name"], "A & B")
        self.assertEqual(sbc_links(source, "IL"), {})

    def test_invalid_csr_or_wrong_area(self):
        with self.assertRaises(ValueError):
            sbc_links(self.link("04", "Example CSR 150"), "VA")
        with self.assertRaises(ValueError):
            sbc_links(self.link("01", "A") * 2, "VA")
        links = sbc_links(self.link("01", "Base"), "VA")
        with self.assertRaises(ValueError):
            match_designs(
                [{"name": "Base", "area": "Oscar Chicago Select"}],
                links,
                {self.pid: {"metal": "Bronze"}},
            )
        with self.assertRaises(ValueError):
            match_designs(
                [{"name": "Base", "area": "Oscar Virginia"}],
                links,
                {self.pid: {"metal": "Silver"}},
            )

    def test_family_limits(self):
        self.assertEqual(limits("$1,000.00 / $2,000.00")["family_usd"], 2000)
        with self.assertRaises(ValueError):
            limits("$5.00 / $15.00")

    def test_independent_city(self):
        lookup = {
            "51036": ["Charles City County"],
            "51059": ["Fairfax County"],
            "51600": ["Fairfax city"],
        }
        lead = "Service Area means the Virginia counties and cities. It includes the following: "
        self.assertEqual(
            area_counties(lead + "Charles City, and Fairfax City.", lookup),
            ["51036", "51600"],
        )
        self.assertEqual(area_counties(lead + "Fairfax.", lookup), ["51059"])
        with self.assertRaises(ValueError):
            area_counties(lead + "Fairfax (partial).", lookup)
        with self.assertRaises(ValueError):
            area_counties(lead + "Fairfax, Fairfax.", lookup)

    def test_medical_only(self):
        url = TIC + "negotiated_rates/20261201/oscar/20261201-oscar-027-in-network.json"
        group = {
            "reporting_plans": [
                {
                    "plan_id": self.pid[:10],
                    "plan_market_type": "individual",
                    "plan_id_type": "hios",
                    "plan_name": "Individual Virginia",
                    "issuer_name": "Oscar Insurance Company",
                }
            ],
            "in_network_files": [
                {"location": url},
                {"location": TIC + "davis_vision/other.zip"},
            ],
        }
        index = {
            "reporting_entity_name": "oscar",
            "last_updated_on": "2026-12-01",
            "reporting_structure": [group],
        }
        self.assertEqual(medical_file(index, self.pid[:10])["url"], url)
        group["in_network_files"].append({"location": url.replace("-027-", "-028-")})
        with self.assertRaises(ValueError):
            medical_file(index, self.pid[:10])


class VirginiaTest(unittest.TestCase):
    def test_complete_rate_schedules(self):
        rows = [
            {
                "age_band": age,
                "area": "1",
                "hios_id": "a",
                "monthly_cents": "12500",
                "tobacco_rule": "No Preference",
                "tobacco_monthly_cents": "",
            }
            for age in AGES
        ]
        keys = {("a", "1")}
        self.assertEqual(len(load_schedules(rows, keys)["a", "1"]), 51)
        for changed in [
            rows + rows[:1],
            rows[1:],
            [dict(rows[0], tobacco_rule="Other"), *rows[1:]],
        ]:
            with self.assertRaises(ValueError):
                load_schedules(changed, keys)

    def test_model_deltas_are_cents(self):
        amounts = [15001] * 51
        result = residuals(
            {"CLBR_PLAN_ADJ_IDX_RT": "$100.00"}, Decimal("1.5"), [1000] * 51, amounts
        )
        self.assertEqual(result, [1] * 51)

    def test_optimum_product_excludes_ancillary(self):
        plan = {
            "plan_id": "24251VA007",
            "plan_id_type": "HIOS",
            "plan_market_type": "individual",
            "issuer_name": "Optimum-Choice-Inc-",
            "plan_name": "Virginia-Provider-Network",
        }
        groups = [
            {"reporting_plans": [plan], "in_network_files": [{"location": "medical"}]},
            {
                "reporting_plans": [dict(plan, plan_name="Vision")],
                "in_network_files": [{"location": "vision"}],
            },
        ]
        self.assertEqual(
            index_urls({"reporting_structure": groups}, "24251VA0070011"),
            (["medical"], []),
        )
        with self.assertRaises(ValueError):
            index_urls({"reporting_structure": groups}, "24251VA0060011")

    def test_missing_kaiser_plan_held(self):
        self.assertEqual(
            index_urls({"reporting_structure": []}, "95185VA0530025"), ([], [])
        )

    def test_sentara_alternate_labels(self):
        plan = {
            "plan_id": "20507VA1410001",
            "plan_id_type": "hios",
            "plan_market_type": "individual",
            "issuer_name": "SENTARA HEALTH PLANS",
            "plan_name": "20507VA1410001",
        }
        groups = [
            {
                "reporting_plans": [plan],
                "in_network_files": [{"location": "a"}, {"location": "b"}],
            },
            {
                "reporting_plans": [dict(plan, plan_name="Off Exchange")],
                "in_network_files": [{"location": "a"}],
            },
        ]
        self.assertEqual(
            index_urls({"reporting_structure": groups}, plan["plan_id"]),
            (["a", "b"], ["Off Exchange"]),
        )


class PennsylvaniaTest(unittest.TestCase):
    def test_many_to_one(self):
        rows = [
            "Plan 1 16322PA0040008 PPO DM 16481PA0050113 Silver On/Off 1",
            "Plan 2 16322PA0040048 PPO DM 16481PA0050113 Silver On/Off 1",
            "Plan 3 16481PA0050119 PPO N Bronze On/Off 2",
            "Plan 4 16481PA0050120 PPO N Bronze Off 2",
        ]
        self.assertEqual(
            plan_changes(rows),
            {
                "16481PA0050113": ["16322PA0040008", "16322PA0040048"],
                "16481PA0050119": [],
            },
        )
        with self.assertRaises(ValueError):
            plan_changes(rows + rows[:1])

    def test_wrapped_counties(self):
        rows = [
            " " * 193 + "Allegheny, Butler,",
            ("16481PA0120003".ljust(120) + "On/Off").ljust(193) + "Washington",
            ("16481PA0050106".ljust(120) + "On/Off").ljust(193) + "Perry",
        ]
        names = {
            "allegheny": "42003",
            "butler": "42019",
            "washington": "42125",
            "perry": "42099",
        }
        self.assertEqual(
            covered(rows, names),
            {
                "16481PA0120003": {"42003", "42019", "42125"},
                "16481PA0050106": {"42099"},
            },
        )

    def test_perry_needs_matching_area_schedule(self):
        rows = {
            ("p", c): {"rates": {"9": [51440] * 51}}
            for c in ("42041", "42043", "42075")
        }
        offers = {**rows, ("p", "42099"): {"rating_area": "9"}}
        check_perry({"p": 51440}, rows, offers)
        with self.assertRaises(ValueError):
            check_perry({"p": 51404}, rows, offers)

    def test_predecessor_network_must_match(self):
        old = "16322PA0050033"
        history = {
            old: {"NETWORK ID": "PAN007", "PLAN MARKETING NAME": "New - Select Network"}
        }
        url = "https://content.upmchp.com/publicweb/2026-12-01/in-network-rates/156529-in-network-rates.json"
        plan = {
            "issuer_name": "UPMC Health Options",
            "plan_id": old,
            "plan_name": "Old - Select Network",
            "plan_market_type": "individual",
            "plan_id_type": "HIOS",
        }
        idx = {
            "reporting_entity_name": "UPMC Health Plan",
            "last_updated_on": "2026-11-23",
            "reporting_structure": [
                {"reporting_plans": [plan], "in_network_files": [{"location": url}]}
            ],
        }
        self.assertTrue(
            index_routes(idx, history, {url: {"hash"}})[old]["benefit_label_changed"]
        )
        plan["plan_name"] = "Old - Partner Network"
        with self.assertRaises(ValueError):
            index_routes(idx, history, {url: {"hash"}})

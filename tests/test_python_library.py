"""Exercise the public reader using small, synthetic offline releases."""

import hashlib
import json
import runpy
import unittest
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import duckdb

import benefitpredict as bp


class ReaderTests(unittest.TestCase):
    def setUp(self):
        build = Path(__file__).resolve().parents[1] / "build"
        build.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=build)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / bp.REVISION
        env = patch.dict("os.environ", BENEFITPREDICT_CACHE=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        mock = patch(
            "benefitpredict.downloads.urlopen",
            side_effect=AssertionError("unexpected network request"),
        )
        self.remote = mock.start()
        self.addCleanup(mock.stop)

    def write(self, state, tables):
        folder = self.cache / state
        folder.mkdir(parents=True)
        with duckdb.connect() as db:
            for name, query in tables.items():
                db.execute(
                    f"COPY ({query}) TO ? (FORMAT PARQUET)",
                    [str(folder / (name + ".parquet"))],
                )
        return folder

    def test_coverage_reader(self):
        state = self.root / "KY"
        state.mkdir(exist_ok=True)
        file = state / "coverage.parquet"
        with duckdb.connect() as db:
            db.execute(
                """copy (select 'KY' as state,'21001' as county,
                'p'||i::varchar as plan_id,0 as priced_services from range(550) t(i))
                to ? (format parquet)""",
                [str(file)],
            )
        (self.root / "manifest.json").write_text(
            json.dumps(
                {"coverage": {"KY": hashlib.sha256(file.read_bytes()).hexdigest()}}
            )
        )
        reader = bp.Dataset(state)
        self.assertEqual(len(list(reader.service_coverage())), 550)
        self.assertEqual(
            len(list(reader.service_coverage(county="21001", plan_id="p1"))), 1
        )
        self.assertFalse(list(reader.service_coverage(plan_id="p2' OR 1=1")))
        with self.assertRaises(ValueError):
            list(reader.service_coverage(county="Adair"))
        file.write_bytes(b"drift")
        with self.assertRaisesRegex(ValueError, "checksum"):
            list(reader.service_coverage())

    def test_market(self):
        folder = self.write(
            "AL",
            {
                "providers": """SELECT * FROM (VALUES ('01001', 0, 'A', 'Town'), ('01003', 0, 'B', 'City'))
                            t(county, provider_id, provider, city)""",
                "prices": """SELECT '01001' county, 0 provider_id, '0001U' code, 'n' network,
                         'negotiated' basis, [101, 1200] cents, 'lab' as role, '' as modifier, date '2026-12-01' as snapshot""",
                "plans": """SELECT * FROM (VALUES
                         ('01001', 'n', 'p', 2026, 'exact', 'x', 0, 'A', 'Plan'),
                         ('01001', NULL, 'q', 2027, NULL, 'y', 0, 'A', 'Other'),
                         ('01003', 'n', 'r', 2026, 'exact', 'z', 0, 'B', 'Other'))
                         t(county, network, plan_id, year, evidence, catalog, ordinal, carrier, name)""",
                "catalog": """SELECT 'x' AS catalog, 0 AS ordinal, 2026 AS year, 'p' plan_id,
                         '{"zips":["01234"],"rates":{"1":[101,null],"2":[220]},"benefits":{"lab":"covered"}}' plan_json""",
            },
        )
        (folder / "counties.json").write_text(
            '{"counties":{"01001":["Autauga County","2"],"01003":["Baldwin","1"]},"catalogs":{"x":{"areas":{"012":"1","01235":"2"}}}}'
        )
        (folder / "snapshot.json").write_text("{}")
        self.assertEqual(bp.cached_states(), ("AL",))
        market = bp.load("al")
        self.assertEqual(market.codes("Autauga"), ["0001U"])
        plan = next(market.plans("01001", year=2026))
        self.assertEqual(plan["zips"], ["01234"])
        self.assertEqual(plan["benefits"], {"lab": "covered"})
        self.assertIsNone(plan["premiums"])
        self.assertEqual(plan["premiums_by_area"]["2"], (Decimal("2.20"),))
        local = next(market.plans("Autauga", year=2026, zip_code="01234"))
        self.assertEqual(local["premiums"], (Decimal("1.01"), None))
        exporter = Path(__file__).resolve().parents[1] / "site/guides/export_market.py"
        export = runpy.run_path(str(exporter))["market"]
        with patch.object(bp, "REVISION", "different-default"):
            county = export(market, "Autauga", 2026, "0001u", "01234")
        self.assertEqual(county["revision"], market.revision)
        self.assertEqual((county["county"], county["code"]), ("01001", "0001U"))
        self.assertEqual(county["plans"][0]["premiums_cents"], [101, None])
        self.assertEqual(county["prices"][0]["cents"], [101, 1200])
        self.assertEqual(county["prices"][0]["network"], county["plans"][0]["network"])
        self.assertFalse(list(market.plans("01001", year=2026, zip_code="01235")))
        with self.assertRaises(ValueError):
            next(market.plans(zip_code="1234"))
        self.assertIsNone(next(market.plans(year=2027))["network"])
        (row,) = market.prices("0001u", year=2026, evidence="exact", provider_id=0)
        self.assertEqual((row["plan_id"], row["provider"]), ("p", "A"))
        self.assertEqual(row["usd"], (Decimal("1.01"), Decimal("12.00")))
        self.assertFalse(list(market.prices("0001U", plan_id="q")))
        availability = market.price_availability(
            "0001U", county="Autauga", plan_id="p", year=2026
        )
        self.assertEqual(availability["comparable_organizations"], 1)
        self.assertEqual(availability["organizations"], 1)
        self.assertEqual(availability["evidence"], "exact")
        self.assertEqual(str(availability["latest"]), "2026-12-01")
        self.assertEqual(
            market.price_availability("0001U", county="01001", plan_id="q", year=2027)[
                "organizations"
            ],
            0,
        )
        with self.assertRaises(ValueError):
            market.price_availability(
                "0001U", county="01001", plan_id="p", year=2026, zip_code="01235"
            )
        self.assertFalse(list(market.prices("x' OR true --")))
        with self.assertRaises(ValueError):
            list(market.prices(1))
        with self.assertRaises(ValueError):
            market.providers("1001")

    def test_washington(self):
        self.write(
            "WA",
            {
                "providers": """SELECT 'King' county, 1 provider_id, 'A' provider, 'Town' city,
                            ['n'] referral_networks""",
                "prices": """SELECT 'King' county, 1 provider_id, '99213' code, 'n' network,
                         'unverified' link, [100] cents""",
                "plans": """SELECT 'King' county, 'p' plan_id, 2027 AS year, 'n' network, 'A' carrier,
                        'Plan' AS name, '{"lab":"covered"}' benefits_json, '{}' details_json,
                        [1.01::DECIMAL(10,2),NULL] premiums""",
            },
        )
        wa = bp.load("WA")
        self.assertEqual(wa.counties()["53033"], "King County")
        plan = next(wa.plans("king county"))
        self.assertEqual(plan, next(wa.plans("53033")))
        self.assertEqual(plan["benefits"], {"lab": "covered"})
        self.assertEqual(plan["premiums"], (Decimal("1.01"), None))
        self.assertEqual(wa.codes("53033"), ["99213"])
        provider = next(wa.providers("53033"))
        price = next(
            wa.prices("99213", county="53033", year=2027, evidence="unverified")
        )
        for item in [provider, price, plan]:
            self.assertEqual(
                (item["state"], item["county"], item["county_name"]),
                ("WA", "53033", "King County"),
            )
        self.assertTrue(price["referral"])
        self.assertEqual(price["evidence"], "unverified")
        self.assertFalse(list(wa.prices("99213", evidence="exact")))
        with wa.connect() as db:
            self.assertEqual(
                db.execute("SELECT county FROM plans").fetchone(), ("King",)
            )

    def test_wa_network_prices_without_plan_filter(self):
        self.write(
            "WA",
            {
                "providers": """SELECT county, 1 provider_id, []::VARCHAR[] referral_networks
                                FROM (VALUES ('King'), ('Pierce')) t(county)""",
                "prices": """SELECT county, 1 provider_id, '99213' code, 'n' network,
                             'verified' link, [100] cents
                             FROM (VALUES ('King'), ('Pierce')) t(county)""",
                "plans": """SELECT 'King' county, plan_id, 2027 AS year, 'n' network,
                            'A' carrier, 'Plan' AS name, '{}' benefits_json, '{}' details_json,
                            [1.01::DOUBLE, NULL] premiums FROM (VALUES ('p'), ('q')) t(plan_id)""",
            },
        )
        wa = bp.load("WA")
        (price,) = wa.prices("99213", county="King", evidence="verified")
        self.assertIsNone(price["plan_id"])
        offerings = wa.prices("99213", county="King", evidence="verified", year=2027)
        self.assertEqual({p["plan_id"] for p in offerings}, {"p", "q"})
        premiums = next(wa.plans())["premiums"]
        self.assertEqual(premiums, (Decimal("1.01"), None))
        self.assertIsInstance(premiums[0], Decimal)
        self.assertFalse(list(wa.plans("Pierce")))
        self.assertEqual(next(wa.providers("53053"))["county_name"], "Pierce County")
        self.assertEqual(
            {p["county"] for p in wa.prices("99213", evidence="verified")},
            {"53033", "53053"},
        )

    def test_directory(self):
        self.write(
            "medicaid",
            {"directory": """SELECT 'TX' AS state, '{"plans":[]}' AS directory"""},
        )
        (self.cache / "medicaid/directory.json").write_text("{}")
        directory = bp.load("medicaid")
        self.assertEqual(list(directory.directory("tx")), [{"plans": []}])
        self.assertFalse(list(directory.directory("WA")))
        with self.assertRaises(ValueError):
            directory.counties()

    def test_explicit_download(self):
        with self.assertRaises(FileNotFoundError):
            bp.load("DC")
        for state in ("../WA", "XX"):
            with self.assertRaises(ValueError):
                bp.download(state)
        with self.assertRaises(ValueError):
            bp.download("WA", revision="main")
        payload = b"test"
        manifest = {
            "sha": bp.REVISION,
            "siblings": [
                {
                    "rfilename": "medicaid/directory.parquet",
                    "size": 4,
                    "lfs": {"sha256": hashlib.sha256(payload).hexdigest()},
                },
                {
                    "rfilename": "medicaid/directory.json",
                    "size": 4,
                    "blobId": hashlib.sha1(
                        b"blob 4\0test", usedforsecurity=False
                    ).hexdigest(),
                },
            ],
        }
        for body in (b"oops", payload):
            self.remote.side_effect = [
                BytesIO(json.dumps(manifest).encode()),
                BytesIO(payload),
                BytesIO(body),
            ]
            if body != payload:
                with self.assertRaises(ValueError):
                    bp.download("medicaid")
                self.assertEqual(list(self.cache.iterdir()), [])
            else:
                result = bp.download("medicaid")
                self.assertEqual(bp.download("medicaid").path, result.path)
                self.assertEqual((result.path / "directory.json").read_bytes(), payload)

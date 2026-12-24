"""Candidate SDK tests. All fixtures are synthetic and offline."""

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import duckdb

import benefitpredict as bp

NATIVE = importlib.util.find_spec("benefitpredict_native") is not None
BUILD = Path(__file__).resolve().parents[1] / "build"


class PricingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        BUILD.mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=BUILD)
        cls.addClassCleanup(folder.cleanup)
        cls.wa = bp.Dataset(Path(folder.name) / "WA")
        cls.al = bp.Dataset(Path(folder.name) / "AL")
        cls.wa.path.mkdir()
        cls.al.path.mkdir()

        def write(dataset, table, query):
            with duckdb.connect() as db:
                db.execute(
                    f"COPY ({query}) TO ? (FORMAT PARQUET)",
                    [str(dataset.path / f"{table}.parquet")],
                )

        write(
            cls.wa,
            "plans",
            """SELECT 'King' county,'n' network,2027 AS year,
            p AS plan_id, p AS name,'x' carrier, 'Gold' metal, [rate::DOUBLE] premiums,
            '{"deductible":500,"oop_max":8000,"rules":{"rx2":{"coins":0.5,"ded":true},"pcp":{"copay":15,"ded":false}}}' benefits_json,
            '{}' details_json FROM (VALUES ('a',100.01),('b',101.23)) t(p,rate)""",
        )
        write(
            cls.wa,
            "providers",
            """SELECT 'King' county,0 provider_id,'Office' provider,
             ['n'] referral_networks""",
        )
        write(
            cls.wa,
            "prices",
            """SELECT 'King' county,'n' network,0 provider_id,
              '99213' code,'primary' AS role,'' modifier,'verified' link,
              DATE '2026-10-01' AS snapshot,basis,cents FROM
              (VALUES ('negotiated',[12345]),('derived',[200,300])) t(basis,cents)""",
        )
        write(
            cls.al,
            "plans",
            """SELECT '01001' county,'n' network,2027 AS year,
            'q' plan_id, 'N' AS name,'x' carrier, 'Bronze' metal,
            'book' AS catalog,1 AS ordinal,'exact' evidence""",
        )
        write(
            cls.al,
            "catalog",
            """SELECT 'book' AS catalog,1 AS ordinal,2027 AS year,
              'q' plan_id,'{"id":"q","rates":{"1":[10001],"2":[500]},"zips":["01234"]}' plan_json""",
        )
        (cls.al.path / "counties.json").write_text(
            '{"counties":{"01001":["Autauga County","2"]},"catalogs":{"book":{"areas":{"012":"1"}}}}'
        )
        cls.household = bp.Household("King", [34])

    def test_request(self):
        h = bp.Household(
            "King County",
            [36],
            income=0,
            prior=[bp.PriorSpending(paid=Decimal("0.03"))],
        )
        care = bp.Care(
            primary_care=1,
            procedures=["73721"],
            prescriptions=["metformin"],
            events=[bp.Claim("lab", 0)],
        )
        data = bp.request(self.wa, h, care, year=2027, plan_id="a")["input"]
        self.assertEqual(data["county"], "53033")
        self.assertEqual(data["household"]["income_cents"], 0)
        self.assertEqual(data["household"]["prior"][0]["paid_cents"], 3)
        self.assertEqual(len(data["plans"]), 2)
        self.assertEqual(
            sorted(p["premiums_cents"] for p in data["plans"]), [[10001], [10123]]
        )
        self.assertTrue(all("allowed_cents" not in c for c in data["care"][:3]))
        self.assertEqual(data["care"][3]["allowed_cents"], 0)
        self.assertEqual(json.loads(json.dumps(data)), data)

    def test_insulin_requires_explicit_confirmation(self):
        care = bp.Care(
            prescriptions=["insulin"],
            events=[
                bp.Claim("rx1", allowed=110),
                bp.Claim("rx1", allowed=110, insulin=True),
            ],
        )
        events = bp.request(self.wa, self.household, care, year=2027)["input"]["care"]
        self.assertNotIn("insulin", events[0])
        self.assertNotIn("insulin", events[1])
        self.assertIs(events[2]["insulin"], True)

    def test_preserve_national_identifiers(self):
        h = bp.Household("01001", [36], zip_code="01234")
        data = bp.request(self.al, h, year=2027)["input"]
        self.assertEqual(data["county"], "01001")
        p = data["plans"][0]
        self.assertEqual(p["premiums_cents"], [10001])
        self.assertEqual(
            p["provenance"], {"rating_area": "1", "ordinal": 1, "catalog": "book"}
        )
        self.assertEqual(p["zips"], ["01234"])
        with self.assertRaises(bp.EngineError):
            bp.request(
                self.al, bp.Household("01001", [36], zip_code="01235"), year=2027
            )

    def test_practice(self):
        def prices(basis):
            event = bp.Claim("pcp", code="99213", provider_id=0, basis=basis)
            care = bp.Care(events=[event])
            data = bp.request(self.wa, self.household, care, year=2027)["input"]
            return data["plans"][0]["prices"]

        self.assertEqual(prices(None), {})
        self.assertEqual(prices("derived"), {})
        value = prices("negotiated")["99213"]
        self.assertEqual(value["allowed_cents"], 12345)
        source = value["provenance"]
        self.assertEqual(source["snapshot"], date(2026, 10, 1).isoformat())
        self.assertTrue(source["referral"])
        self.assertEqual(source["evidence"], "verified")
        self.assertEqual(source["county"], "53033")

    def test_bad_money(self):
        for amount in (-1, Decimal("0.001"), float("nan"), True, 10**18):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                bp.request(
                    self.wa,
                    self.household,
                    bp.Care(events=[bp.Claim("pcp", amount)]),
                    year=2027,
                )

    def test_native_absent(self):
        with patch.dict(sys.modules, benefitpredict_native=None):
            self.assertEqual(len(list(self.wa.plans())), 2)
            with self.assertRaises(bp.EngineError) as caught:
                self.wa.rank_plans(self.household, year=2027)
        self.assertEqual(caught.exception.code, "missing_native")

    def test_binding_failures(self):
        def crash(_):
            raise RuntimeError("native failure")

        for fn, code in [
            (crash, "native_failure"),
            (lambda _: "{", "invalid_response"),
            (lambda _: '{"schema_version":2,"result":0}', "unsupported_version"),
            (
                lambda _: '{"schema_version":1,"engine_version":"0.2.0","result":null}',
                "invalid_response",
            ),
        ]:
            native = SimpleNamespace(execute_json=fn, __version__=bp.__version__)
            with (
                patch.dict(sys.modules, benefitpredict_native=native),
                self.assertRaises(bp.EngineError) as caught,
            ):
                bp.execute({})
            self.assertEqual(caught.exception.code, code)

    @unittest.skipUnless(NATIVE, "Optional native wheel required")
    def test_native_confirmed_insulin(self):
        care = bp.Care(events=[bp.Claim("rx2", allowed=180, insulin=True, count=2)])
        quote = self.wa.estimate("a", self.household, care, year=2027)
        self.assertEqual(quote.care, Decimal("70.00"))
        cash = bp.Care(events=[bp.Claim("rx2", allowed=180, uncovered=True, cash=25)])
        excluded = self.wa.estimate("a", self.household, cash, year=2027)
        self.assertEqual(excluded.care, Decimal("25.00"))
        self.assertTrue(excluded.breakdown[0]["uncovered"])
        self.assertIsNone(excluded.worst_case)
        self.assertEqual(
            bp.Claim("lab", 100, facility=225)._wire()["facility_cents"], 22500
        )
        self.assertEqual(quote.breakdown[0]["rule"]["insulin_cap_cents"], 3500)
        with self.assertRaises(bp.EngineError) as caught:
            self.al.rank_plans(
                bp.Household("01001", [34], zip_code="01234"), care, year=2027
            )
        self.assertEqual(caught.exception.code, "invalid_input")

    @unittest.skipUnless(NATIVE, "Optional native wheel required")
    def test_native_estimates(self):
        care = bp.Care(
            events=[bp.Claim("pcp", code="99213", provider_id=0, basis="negotiated")]
        )
        quotes = self.wa.rank_plans(self.household, care, year=2027)
        quote = self.wa.estimate("a", self.household, care, year=2027)
        self.assertEqual(quote, quotes[0])
        self.assertEqual(quote.care, Decimal("15.00"))
        self.assertEqual(quote.annual_cost, Decimal("1215.12"))
        self.assertTrue(quote.breakdown[0]["provenance"]["referral"])
        self.assertIn("$1,215.12", quote.explain())
        unknown = self.wa.estimate(
            "a", self.household, bp.Care(primary_care=1), year=2027
        )
        self.assertIsNone(unknown.annual_cost)
        self.assertEqual(unknown.issues[0].code, "missing_price")
        with self.assertRaises(bp.EngineError) as caught:
            self.wa.rank_plans(bp.Household("King", [34], months=0), year=2027)
        self.assertEqual(caught.exception.code, "invalid_input")

    @unittest.skipUnless(NATIVE, "Optional native wheel required")
    def test_simulate(self):
        houses = [self.household, bp.Household("53033", [50], months=1), self.household]
        sim = self.wa.simulate(houses, year=2027, batch_size=2)
        self.assertEqual(
            list(self.wa.simulate(iter(houses), year=2027, batch_size=1, workers=2)),
            list(sim),
        )
        with self.assertRaises(ValueError):
            self.wa.simulate(houses, year=2027, workers=0)
        with self.assertRaises(bp.EngineError):
            list(
                self.wa.simulate(
                    [self.household, bp.Household("King", [45], months=0)],
                    year=2027,
                    workers=2,
                    batch_size=1,
                )
            )
        self.assertEqual(
            [c.plans for c in sim], [self.wa.rank_plans(h, year=2027) for h in houses]
        )
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            path = Path(folder) / "out.parquet"
            sim.to_parquet(path)
            with self.assertRaises(FileExistsError):
                sim.to_parquet(path)
            with duckdb.connect() as db:
                table = db.read_parquet(str(path))
                self.assertEqual(table.count("*").fetchall()[0][0], 6)
                self.assertNotIn("income", table.columns)
                self.assertEqual(
                    table.filter("household_index = 1 and rank = 1")
                    .project("annual_cost")
                    .fetchall()[0],
                    (Decimal("100.01"),),
                )

    @unittest.skipUnless(NATIVE, "Optional native wheel required")
    def test_interleaved_locations(self):
        from benefitpredict import pricing

        houses = [
            bp.Household(
                "King" if i % 2 else "53033",
                [34],
                months=i + 1,
                zip_code="98101" if i % 2 else "98102",
            )
            for i in range(9)
        ]
        expected = [self.wa.rank_plans(h, year=2027) for h in houses]
        for workers in (1, 2):
            with (
                patch.object(self.wa, "_offerings", wraps=self.wa._offerings) as lookup,
                patch.object(pricing, "execute", wraps=pricing.execute) as execute,
            ):
                results = list(
                    self.wa.simulate(
                        iter(houses), year=2027, batch_size=4, workers=workers
                    )
                )
                self.assertEqual(lookup.call_count, 2)
                self.assertEqual(execute.call_count, 5)
                self.assertEqual([c.index for c in results], list(range(9)))
                self.assertEqual([c.plans for c in results], expected)

    def test_simulation_cache_scope_and_provider_boundaries(self):
        houses = [bp.Household("King", [34], zip_code=str(98100 + i)) for i in range(9)]
        sim = self.wa.simulate(houses + houses[:1], year=2027, batch_size=1)
        with patch.object(self.wa, "_offerings", wraps=self.wa._offerings) as lookup:
            list(sim._requests())
            self.assertEqual(lookup.call_count, 10)
            next(sim._requests())
            self.assertEqual(lookup.call_count, 11)
        care = bp.Care(events=[bp.Claim("pcp", code="99213", provider_id=0)])
        with self.assertRaisesRegex(ValueError, "County-scoped"):
            list(
                self.wa.simulate(
                    [self.household, bp.Household("Pierce", [34])], care, year=2027
                )
            )

    def test_empty_export_and_exclusive_copy(self):
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            path = Path(folder) / "out.parquet"
            sim = self.wa.simulate([], year=2027)
            with patch("os.link", side_effect=PermissionError):
                sim.to_parquet(path)
            with duckdb.connect() as db:
                table = db.read_parquet(str(path))
                self.assertEqual(table.fetchall(), [])
                schema = dict(zip(table.columns, map(str, table.types)))
                self.assertEqual(schema["annual_cost"], "DECIMAL(18,2)")
                self.assertEqual(schema["issue_codes"], "VARCHAR[]")
                self.assertEqual(schema["estimated_limits"], "BOOLEAN")

            def competing_writer(source, target):
                target.write_bytes(b"existing")
                raise PermissionError

            other = path.with_name("other.parquet")
            with (
                patch("os.link", side_effect=competing_writer),
                self.assertRaises(FileExistsError),
            ):
                sim.to_parquet(other)
            self.assertEqual(other.read_bytes(), b"existing")

    def test_failed_copy_cleans_up(self):
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            path = Path(folder) / "out.parquet"
            with (
                patch("os.link", side_effect=NotImplementedError),
                patch("shutil.copyfileobj", side_effect=OSError("disk full")),
                self.assertRaisesRegex(OSError, "disk full"),
            ):
                self.wa.simulate([], year=2027).to_parquet(path)
            self.assertFalse(path.exists())

    @unittest.skipUnless(NATIVE, "Optional native wheel required")
    def test_contract(self):
        req = {
            "schema_version": 1,
            "operation": "annual_total",
            "input": {"monthly_cents": 0, "care_cents": 0, "months": 1},
        }
        self.assertEqual(bp.execute(req), {"total_cents": 0})
        with self.assertRaises(bp.EngineError) as caught:
            bp.execute(dict(req, schema_version=2))
        self.assertEqual(caught.exception.code, "unsupported_version")


class WashingtonCatalogTests(unittest.TestCase):
    def test_pinned_manifest_and_county_files(self):
        import hashlib
        from benefitpredict import washington

        with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
            root = Path(tmp)
            data = root / "king" / "data"
            data.mkdir(parents=True)
            plan = {
                "id": "x",
                "name": "Local",
                "metal": "Silver",
                "carrier": "a",
                "net": "b",
                "premiums": [50.29],
                "design": "silver",
                "csr": "standard",
            }
            entries = []
            for name, obj in (
                (
                    "plans",
                    {
                        "2027": {
                            "plans": [plan],
                            "designs": {"silver": {}, "silver94": {"deductible": 100}},
                        }
                    },
                ),
                (
                    "services",
                    {
                        "services": [
                            {
                                "id": "pcp",
                                "benefit": "pcp",
                                "per": "visit",
                                "price": {
                                    "a": {"n": 5, "mid": 98},
                                    "b": {"n": 2, "mid": 120},
                                },
                            }
                        ]
                    },
                ),
            ):
                path = data / f"{name}.json"
                path.write_text(json.dumps(obj))
                entries.append(
                    {
                        "path": path.relative_to(root).as_posix(),
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                )
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps({"entries": entries, "version": washington._VERSION})
            )
            with self.assertRaises(bp.EngineError):
                bp.WashingtonCatalog(root)
            with patch.object(
                washington, "_PIN", hashlib.sha256(manifest.read_bytes()).hexdigest()
            ):
                catalog = bp.WashingtonCatalog(root)
            h = bp.Household(county="King County", ages=[30])
            row = bp.request(catalog, h, year=2027)["input"]["plans"][0]
            self.assertEqual(row["premiums_cents"], [5029])
            self.assertEqual(row["prices"]["pcp"]["allowed_cents"], 12000)
            self.assertEqual(row["details"]["csr_designs"]["94"]["deductible"], 100)
            with self.assertRaises(ValueError):
                bp.request(
                    catalog,
                    h,
                    bp.Care(events=[bp.Claim("pcp", code="99213", provider_id=1)]),
                    year=2027,
                )
            (data / "services.json").write_bytes(b"{}")
            with self.assertRaises(bp.EngineError):
                bp.request(catalog, h, year=2027)

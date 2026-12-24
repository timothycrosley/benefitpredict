"""Exercise the public reader using small, synthetic offline releases."""

import hashlib
import json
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

    def test_market(self):
        folder = self.write(
            "AL",
            {
                "providers": """SELECT * FROM (VALUES ('01001', 0, 'A', 'Town'), ('01003', 0, 'B', 'City'))
                            t(county, provider_id, provider, city)""",
                "prices": """SELECT '01001' county, 0 provider_id, '0001U' code, 'n' network,
                         'negotiated' basis, [101, 1200] cents""",
                "plans": """SELECT * FROM (VALUES
                         ('01001', 'n', 'p', 2026, 'exact', 'x', 0, 'A', 'Plan'),
                         ('01001', NULL, 'q', 2027, NULL, 'y', 0, 'A', 'Other'),
                         ('01003', 'n', 'r', 2026, 'exact', 'z', 0, 'B', 'Other'))
                         t(county, network, plan_id, year, evidence, catalog, ordinal, carrier, name)""",
                "catalog": """SELECT 'x' AS catalog, 0 AS ordinal, 2026 AS year, 'p' plan_id,
                         '{"zips":["01234"]}' plan_json""",
            },
        )
        (folder / "counties.json").write_text(
            '{"counties":{"01001":["Autauga County"],"01003":["Baldwin"]}}'
        )
        (folder / "snapshot.json").write_text("{}")
        self.assertEqual(bp.cached_states(), ("AL",))
        market = bp.load("al")
        self.assertEqual(market.codes("Autauga"), ["0001U"])
        self.assertEqual(
            next(market.plans("01001", year=2026))["plan"]["zips"], ["01234"]
        )
        self.assertIsNone(next(market.plans(year=2027))["network"])
        (row,) = market.prices("0001u", year=2026, evidence="exact", provider_id=0)
        self.assertEqual((row["plan_id"], row["provider"]), ("p", "A"))
        self.assertEqual(row["usd"], (Decimal("1.01"), Decimal("12.00")))
        self.assertFalse(list(market.prices("0001U", plan_id="q")))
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
                        'Plan' AS name, 'null' benefits_json, '{}' details_json""",
            },
        )
        wa = bp.load("WA")
        self.assertEqual(wa.counties(), {"King": "King"})
        self.assertEqual(next(wa.plans("king county"))["details"], {})
        self.assertTrue(next(wa.prices("99213", year=2027))["referral"])
        with self.assertRaises(ValueError):
            next(wa.prices("99213", evidence="exact"))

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

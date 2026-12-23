import gzip
import io
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from compression import zstd
from pathlib import Path
from unittest.mock import patch

import duckdb
import httpx
import ijson

from benefitpredict.rate_ingest import ingest
from benefitpredict.rate_inputs import (
    available_rates,
    has_payload,
    load_rosters,
    validate,
)
from benefitpredict.warehouse import download_mrf, find_ingest_binary


def fixture():
    return {
        "provider_references": [
            {"provider_group_id": 1, "provider_groups": [{"npi": [1234567890]}]}
        ],
        "in_network": [
            {
                "billing_code_type": "CPT",
                "billing_code": "12345",
                "negotiated_rates": [
                    {
                        "provider_references": [1],
                        "negotiated_prices": [
                            {"negotiated_rate": 22, "negotiated_type": "negotiated"}
                        ],
                    }
                ],
            }
        ],
    }


def packed(*documents):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, doc in enumerate(documents):
            z.writestr(str(i), doc if isinstance(doc, bytes) else json.dumps(doc))
    return buf.getvalue()


class RateChecks(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=Path("build").absolute())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "source"

    def test_integrity(self):
        data = json.dumps(fixture()).encode()
        for b in (
            b"",
            b"<html>",
            b"{}",
            b'{"in_network":[1]}',
            gzip.compress(b""),
            data[:-2],
            data + data,
            gzip.compress(data)[:-5],
            packed(data, b"{"),
            zstd.compress(data)[:-5],
            b"PKxx",
        ):
            self.path.write_bytes(b)
            self.assertFalse(has_payload(self.path))
        for b in (
            data,
            gzip.compress(data),
            zstd.compress(data),
            packed(data),
            gzip.compress(packed(data)),
            packed(packed(data)),
        ):
            self.path.write_bytes(b)
            self.assertTrue(has_payload(self.path))
            self.assertFalse(has_payload(self.path, len(b) + 1))

    def test_repair(self):
        doc = fixture()
        doc["provider_references"][0]["name"] = '},], "in_network":'
        data = (
            json.dumps(doc)
            .encode()
            .replace(b'}], "in_network"', b'},\r\n], "in_network"')
        )
        self.path.write_bytes(data)
        self.assertTrue(validate(self.path)[0]["repaired"])
        self.assertTrue(has_payload(self.path))
        self.assertEqual(self.path.read_bytes(), data)
        for b in (data[:-1], data + b"{}", data.replace(b"},\r", b"},,\r")):
            self.path.write_bytes(b)
            self.assertFalse(has_payload(self.path))

    def test_scope(self):
        for key, value in (
            ("negotiated_type", "per diem"),
            ("negotiated_type", "percentage"),
            ("negotiated_type", "capitation"),
            ("negotiated_rate", 0),
            ("negotiated_rate", True),
            ("negotiated_rate", "NaN"),
        ):
            j = fixture()
            j["in_network"][0]["negotiated_rates"][0]["negotiated_prices"][0][key] = (
                value
            )
            self.path.write_text(json.dumps(j))
            self.assertFalse(has_payload(self.path))
        j = fixture()
        j["in_network"][0]["billing_code"] = "D1111"
        self.path.write_text(json.dumps(j))
        self.assertFalse(has_payload(self.path))
        j = fixture()
        blocks = j["in_network"][0]["negotiated_rates"]
        blocks[0]["provider_references"] = [2]
        blocks.append({"provider_references": [1], "negotiated_prices": []})
        self.path.write_text(json.dumps(j))
        self.assertFalse(has_payload(self.path))
        self.path.write_bytes(
            packed(
                {"provider_references": fixture()["provider_references"]},
                {"in_network": fixture()["in_network"]},
            )
        )
        self.assertFalse(has_payload(self.path))

    def test_archive(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("create table blobs(sha256,path,stored_bytes)")
        db.execute("create table fetches(url,sha256,fetched_at,kind)")
        for i, b in enumerate(
            [json.dumps(fixture()).encode(), b"{}", gzip.compress(b"")]
        ):
            p = self.root / str(i)
            p.write_bytes(b)
            db.execute("insert into blobs values(?,?,?)", (i, str(p), len(b)))
            db.execute("insert into fetches values('a',?,?,'rate')", (i, i))
        db.execute("insert into fetches values('bad',2,4,'rate')")
        self.assertEqual(available_rates(db), {"a": str(self.root / "0")})

        cache = self.root / "checks.sqlite"
        self.assertEqual(available_rates(db, cache=cache), {"a": str(self.root / "0")})
        with patch(
            "benefitpredict.rate_inputs.has_payload", side_effect=AssertionError
        ):
            self.assertEqual(
                available_rates(db, cache=cache), {"a": str(self.root / "0")}
            )
        p = self.root / "0"
        p.write_bytes(p.read_bytes().replace(b"22", b"00"))
        self.assertEqual(available_rates(db, cache=cache), {})

    def test_direct_prices_and_dates(self):
        j = fixture()
        item = j.pop("in_network")[0]
        item.update(
            provider_references=[1],
            negotiated_rates={"negotiated_prices": [{"Price": 15}]},
        )
        j["in_networks"] = [item]
        j["last_updated_on"] = "2026-12-02"
        data = json.dumps(j)[:-1] + ',"last_updated_on":"12/02/2026"}'
        self.path.write_text(data)
        self.assertTrue(has_payload(self.path))
        self.path.write_text(data.replace("12/02/2026", "12/01/2026"))
        self.assertFalse(has_payload(self.path))
        self.path.write_text(data.replace('"Price": 15', '"Price": 0,"Price": 15'))
        self.assertFalse(has_payload(self.path))

    def test_refresh(self):
        self.path.write_bytes(b"good prior copy")
        url = "https://example.org/rates"
        with patch("benefitpredict.warehouse.httpx.Client") as client:
            response = httpx.Response(
                200, request=httpx.Request("GET", url), content=b"{}"
            )
            client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value = response
            with self.assertRaises(ValueError):
                download_mrf(url, self.path, rate_file=True, force=True)
            self.assertEqual(self.path.read_bytes(), b"good prior copy")

    def test_roster(self):
        url = "https://example.org/123.zip"
        j = fixture()
        ref = j["provider_references"][0]
        ref["location"] = url
        path = self.root / "roster.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(
                "123.json", json.dumps({"provider_groups": ref.pop("provider_groups")})
            )
        manifest = self.root / "map"
        manifest.write_text(json.dumps({url: str(path)}))
        self.path.write_text(json.dumps(j))
        self.assertFalse(has_payload(self.path))
        self.assertTrue(has_payload(self.path, rosters=load_rosters(manifest)))

    def test_ingest(self):
        try:
            binary = find_ingest_binary()
        except FileNotFoundError:
            self.skipTest("Rust reader unavailable")
        a = fixture()
        item = a.pop("in_network")[0]
        item["provider_references"] = [1]
        item["negotiated_rates"] = {"Price": "35.5", "negotiated_type": "fee schedule"}
        a["in_networks"] = [item]
        b = fixture()
        b["provider_references"][0]["provider_groups"][0]["npi"] = "[2345678901]"
        block = b["in_network"][0]["negotiated_rates"][0]
        block["negotiated_price"] = block.pop("negotiated_prices")
        block["negotiated_price"][0].update(
            service_code=[{"service_code": "11"}], billing_code_modifier=[{}]
        )
        self.path.write_bytes(packed({}, packed(a), dict(reversed(list(b.items())))))
        out = self.root / "output"
        self.assertEqual(ingest(self.path, out, binary)["rate_rows"], 2)
        with duckdb.connect() as db:
            rows = db.execute(
                "select npi,negotiated_rate from read_parquet(?) join read_parquet(?) using(rate_group_id) join read_parquet(?) using(provider_group_id) order by npi",
                [
                    str(out / f"{t}.parquet")
                    for t in ("rates", "rate_providers", "providers")
                ],
            ).fetchall()
        self.assertEqual(rows, [("1234567890", 35.5), ("2345678901", 22)])

    @unittest.skipUnless(
        os.getenv("BP_STANDARD_READER"), "requires standard reader build"
    )
    def test_standard_path_and_fallback(self):
        binary = os.environ["BP_STANDARD_READER"]
        plain = json.dumps(fixture()).encode()
        for extension, compress in [("gz", gzip.compress), ("zst", zstd.compress)]:
            path = self.root / f"rates.{extension}"
            out = self.root / extension
            path.write_bytes(compress(plain))
            meta = ingest(path, out, binary, standard=True)
            self.assertTrue(meta["checks"][0]["standard"])
            self.assertEqual(meta["rate_rows"], 1)
            path.write_bytes(
                compress(plain.replace(b'"negotiated_rate":', b'"Price":'))
            )
            converted = ingest(
                path, self.root / (extension + "-alternate"), binary, standard=True
            )
            self.assertFalse(converted["checks"][0].get("standard"))
            self.assertEqual(converted["rate_rows"], 1)
            for doc in [
                plain + b"{}",
                plain[:-1],
                plain.replace(
                    b'"negotiated_rate":', b'"negotiated_rate":0,"negotiated_rate":'
                ),
                plain.replace(b'"provider_group_id": 1', b'"provider_group_id": -1'),
                plain.replace(b'"negotiated_rate": 22', b'"negotiated_rate": 0'),
            ]:
                path.write_bytes(compress(doc))
                bad = self.root / "failed"
                with self.assertRaises((ValueError, ijson.JSONError)):
                    ingest(path, bad, binary, standard=True)
                self.assertFalse(bad.exists())

    @unittest.skipUnless(
        os.getenv("BP_STANDARD_READER"), "requires standard reader build"
    )
    def test_provider_link_beyond_first_batch(self):
        binary = os.environ["BP_STANDARD_READER"]
        doc = fixture()
        path = self.root / "late.gz"
        item = doc["in_network"][0]
        rate = item["negotiated_rates"][0]
        item["negotiated_rates"] = [{**rate, "provider_references": [2]}] * 1050
        path.write_bytes(gzip.compress(json.dumps(doc).encode()))
        with self.assertRaisesRegex(ValueError, "No provider-linked medical rate"):
            ingest(path, self.root / "missing", binary, standard=True)
        self.assertFalse((self.root / "missing").exists())
        item["negotiated_rates"].append(rate)
        path.write_bytes(gzip.compress(json.dumps(doc).encode()))
        meta = ingest(path, self.root / "late", binary, standard=True)
        self.assertEqual(meta["rate_rows"], 1051)

    def test_unsigned_references_and_single_modifier(self):
        from benefitpredict.rate_inputs import convert, members

        doc = fixture()
        group = doc["provider_references"][0]
        group["provider_group_id"] = 2**64 - 1
        block = doc["in_network"][0]["negotiated_rates"][0]
        block["provider_references"] = [1, 2**64 - 1, 2**64 - 2]
        block["negotiated_prices"][0]["billing_code_modifier"] = "TC"
        self.path.write_text(json.dumps(doc))
        out = io.BytesIO()
        for stream in members(self.path):
            self.assertTrue(convert(stream, out, unsigned_ids=True)["price"])
        result = json.loads(out.getvalue())
        actual = result["in_network"][0]["negotiated_rates"][0]
        self.assertEqual(
            actual["negotiated_prices"][0]["billing_code_modifier"], ["TC"]
        )
        ids = actual["provider_references"]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids[1], result["provider_references"][0]["provider_group_id"])
        for value in (-1, 2**64, True, 1.1):
            group["provider_group_id"] = value
            self.path.write_text(json.dumps(doc))
            for stream in members(self.path):
                with self.assertRaises(ValueError):
                    convert(stream, unsigned_ids=True)

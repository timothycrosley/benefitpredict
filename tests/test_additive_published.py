"""Exercise the Pages additions gate offline, including HTTP representation failures."""

import gzip
import hashlib
import io
import json
import unittest
from email.message import Message
from unittest.mock import Mock, patch

from scripts import additive_published as gate


def digest(data):
    return hashlib.sha256(data).hexdigest()


class TestPublishedAdditions(unittest.TestCase):
    def test_pins(self):
        self.assertEqual(
            gate.pin("us/additions.mjs", "revision"),
            gate.pin("guides/market.mjs", "additionsRevision"),
        )

    def test_inventory(self):
        parent = "f" * 64
        index = {
            "schema": 1,
            "parent": parent,
            "states": {"AZ": {}},
            "inputs": dict.fromkeys(gate.KINDS, "a" * 64),
        }
        objects = {}
        for county in ("04001", "04003"):
            entries = {}
            index["states"]["AZ"][county] = entries
            for kind in gate.KINDS:
                data = {
                    "state": "AZ",
                    "county": county,
                    "year": 2027,
                    "fields": ["plans"],
                    "rows": [[["p", "q"]]],
                    "plans": [1, 2],
                    "records": [1, 2],
                }
                raw = gzip.compress(json.dumps(data).encode())
                objects[f"{kind}/AZ/{county}.json.gz"] = raw
                entries[kind] = [2, len(raw), digest(raw)]
        objects["index.json"] = json.dumps(index).encode()
        revision = digest(objects["index.json"])

        def read(path, _size):
            return objects[path.removeprefix(f"releases/additions-{revision}/")]

        with patch.object(
            gate,
            "pin",
            side_effect=lambda _, name: parent if name == "PIN" else revision,
        ):
            self.assertIn("3 county objects", gate.verify(read, full=False))
            self.assertIn("6 county objects", gate.verify(read, full=True))
            raw = objects["prices/AZ/04003.json.gz"]
            objects["prices/AZ/04003.json.gz"] = b"X" * len(raw)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                gate.verify(read, full=True)
            objects["index.json"] += b" "
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                gate.verify(read, full=False)

    def test_http(self):
        path = "releases/additions-test/index.json"

        def fetch(status=200, origin=gate.ORIGIN, encoding=None, county=False):
            client = Mock()
            body = gzip.compress(b"{}")
            response = io.BytesIO(body)
            response.status = status
            response.headers = Message()
            if origin:
                response.headers["Access-Control-Allow-Origin"] = origin
            if encoding:
                response.headers["Content-Encoding"] = encoding
            client.getresponse.return_value = response
            return gate.public_bytes(client, path, len(body) if county else None)

        self.assertEqual(fetch(encoding="gzip"), b"{}")
        self.assertEqual(gzip.decompress(fetch(origin="*", county=True)), b"{}")
        for status in (302, 403, 404, 500):
            with self.assertRaisesRegex(ValueError, "HTTP"):
                fetch(status=status)
        for origin in (None, "https://wrong.example"):
            with self.assertRaisesRegex(ValueError, "CORS"):
                fetch(origin=origin)
        with self.assertRaisesRegex(ValueError, "encoding"):
            fetch(encoding="gzip", county=True)

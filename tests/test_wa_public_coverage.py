import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.medicare import build, fees, HASHES, RAW, OUT
from scripts.wa_public_coverage import Preview


class MedicareReference(unittest.TestCase):
    def test_only_active_standard_rows_and_professional_component(self):
        def row(code="71046", mod="  ", amount="39.28", status="A", qp="9"):
            return (f'"2027","02402","02","{code}","{mod}","{amount}","{amount}",'
                    f'" ","1","{status}","0","0","0","9","0","0","{qp}"')

        result = fees([row(mod="26", amount="10.97"), row(), row(amount="50.22", qp="1"),
                       row(mod="TC"), row(status="X"), row(code="12345")], {"71046"})
        self.assertEqual(result, {"0240202": {"71046": [3928, 1097]}})

    def test_preview_revalidates_modules_and_serves_only_the_versioned_reference(self):
        def headers(path):
            request = object.__new__(Preview)
            request.path = path
            request.request_version = "HTTP/1.1"
            request.wfile = io.BytesIO()
            request.send_response_only(200)
            request.end_headers()
            return request.wfile.getvalue()

        request = object.__new__(Preview)
        request.directory = "site"
        self.assertIn(b"Cache-Control: no-cache", headers("/wa/king/app.js?v=old"))
        prefix = "/releases/medicare-2027.1/US/"
        self.assertNotIn(b"Cache-Control", headers(prefix + "fees.json"))
        self.assertEqual(Path(request.translate_path(prefix + "fees.json")), OUT)
        self.assertEqual(Path(request.translate_path(prefix + "care.json")), OUT.with_name("care.json"))
        self.assertFalse(Path(request.translate_path("/wa/review/plans.json")).exists())

    @unittest.skipUnless(all((RAW / (key + ".zip")).exists() for key in HASHES)
                         and OUT.exists(), "Requires local pinned CMS reference")
    def test_reproducible_reference(self):
        with TemporaryDirectory(dir="build") as tmp:
            output = Path(tmp) / "fees.json"
            build(output=output)
            for name in ("fees.json", "care.json"):
                self.assertEqual((output.parent / name).read_bytes(), (OUT.parent / name).read_bytes())
            data = json.loads(output.read_text())
            self.assertEqual(len(data["pfs"]), 109)
            self.assertEqual(len(data["zip"]), 42730)
            self.assertEqual(data["zip"]["66002"][0], "KS")
            self.assertEqual(data["zip"]["64001"][0], "MO")
            self.assertEqual(data["dme"]["Seattle, WA"]["E0601"]["RR"], 5909)
            self.assertEqual(data["pfs"]["0240202"]["pt"], [8362, 8362])

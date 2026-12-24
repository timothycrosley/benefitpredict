"""Loopback preview of the workplace pages and its compressed objects only."""

import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scripts.wa_ratecommons import PREFIX, ROOT


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/":
            self.send_response(302)
            self.send_header(
                "Location",
                "/us/workplace/"
                if (ROOT / "us-workplace/candidate/report.json").is_file()
                else "/wa/workplace/providers.html",
            )
            self.end_headers()
            return
        release = "/releases/workplace-4f3c12019132a21256d3d2c284ddc186fba222482cba935d50b5a461543f3fcd/US/"
        if path.startswith(release):
            path = "/us/workplace/data/" + path[len(release):]
        files = {
            "/us/workplace/providers.js": ("us/workplace/providers.js", "text/javascript"),
            "/us/workplace/network-areas.js": ("us/workplace/network-areas.js", "text/javascript"),
            "/us/workplace/locality.js": ("us/workplace/locality.js", "text/javascript"),
            "/us/workplace/network.js": ("us/workplace/network.js", "text/javascript"),
            "/us/workplace/data.js": ("us/workplace/data.js", "text/javascript"),
            "/care-vocabulary.js": ("care-vocabulary.js", "text/javascript"),
            "/wa/king/procedure-vocab.js": ("wa/king/procedure-vocab.js","text/javascript"),
            "/us/workplace/": ("us/workplace/index.html", "text/html"),
            "/us/workplace/blocks.js": ("us/workplace/blocks.js", "text/javascript"),
            "/us/workplace/prices.js": ("us/workplace/prices.js", "text/javascript"),
            "/app/privacy.js": ("app/privacy.js", "text/javascript"),
            "/wa/workplace/providers.html": (
                "wa/workplace/providers.html",
                "text/html",
            ),
            "/wa/workplace/providers.js": (
                "wa/workplace/providers.js",
                "text/javascript",
            ),
            "/wa/workplace/": ("wa/workplace/index.html", "text/html"),
            "/wa/workplace/lookup.js": ("wa/workplace/lookup.js", "text/javascript"),
            "/wa/king/styles.css": ("wa/king/styles.css", "text/css"),
            "/wa/king/mark.svg": ("wa/king/mark.svg", "image/svg+xml"),
        }
        compressed = re.fullmatch(
            rf"/{re.escape(PREFIX)}/(index|[A-Z0-9][0-9])\.json\.gz", path
        )
        provider = re.fullmatch(
            r"/releases/wa-workplace-providers-2026\.10\.1/WA/(aetna|bcbs|anthem|cigna|uhc)/"
            r"(providers|codes|networks|MS-DRG-[0-9]{3}|[A-Z0-9]{5})\.json\.gz",
            path,
        )
        supplement = ROOT / "sync/candidate"
        december = re.fullmatch(
            r"/wa/workplace/december/((?:uhc|anthem|bcbs)-dec)/"
            r"(providers|codes|networks|MS-DRG-[0-9]{3}|[A-Z0-9]{5})[.]json[.]gz",
            path,
        )
        us = re.fullmatch(
            r"/us/workplace/data/(index|[A-Z]{2}/(?:providers|[0-9]{5}))[.]json[.]gz",
            path,
        )
        expanded = re.fullmatch(
            r"/us/workplace/data/expanded/(aetna|bcbs|cigna|uhc)/(?:index|[A-Z]{2}/(?:index|providers|part-[0-9]+))[.]json[.]gz",
            path,
        )
        if us or expanded:
            compressed = True
            file = ROOT / "static-workplace/r2" / path[1:]
            mime = "application/json"
        elif december:
            compressed = True
            file = supplement / "web" / december[1] / (december[2] + ".json.gz")
            mime = "application/json"
        elif path == "/wa/workplace/plans.json.gz":
            compressed = True
            file = supplement / "plans.json.gz"
            if not file.exists():
                file = ROOT / "employers/plans.json.gz"
            mime = "application/json"
        elif provider:
            compressed = True
            file = ROOT / "provider/candidate/r2" / path[1:]
            mime = "application/json"
        elif compressed:
            file = ROOT / "candidate/r2" / path[1:]
            mime = "application/json"
        elif path in files:
            name, mime = files[path]
            # The original Washington pilot is served only on loopback.
            root = Path("scripts/preview") if name.startswith("wa/workplace/") else Path("site")
            file = root / name
        else:
            return self.send_error(404)
        if not file.is_file():
            return self.send_error(404)
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(
        ("127.0.0.1", int(os.environ.get("RC_PORT", "8137"))), Preview
    ).serve_forever()

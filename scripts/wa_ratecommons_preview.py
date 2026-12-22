"""Loopback preview of the WA workplace page and its compressed objects only."""
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from scripts.wa_ratecommons import PREFIX, ROOT


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.partition("?")[0]
        files = {
            "/wa/workplace/": ("wa/workplace/index.html", "text/html"),
            "/wa/workplace/lookup.js": ("wa/workplace/lookup.js", "text/javascript"),
            "/wa/king/styles.css": ("wa/king/styles.css", "text/css"),
            "/wa/king/mark.svg": ("wa/king/mark.svg", "image/svg+xml"),
        }
        compressed = re.fullmatch(rf"/{re.escape(PREFIX)}/(index|[A-Z0-9][0-9])\.json\.gz", path)
        if compressed:
            file = ROOT / "candidate/r2" / path[1:]
            mime = "application/json"
        elif path in files:
            name, mime = files[path]
            file = Path("site") / name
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
    ThreadingHTTPServer(("127.0.0.1", 8137), Preview).serve_forever()

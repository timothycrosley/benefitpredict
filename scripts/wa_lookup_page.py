"""Serve just the Washington lookup page and its public-safe fields on loopback."""

import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path("/mnt/benefitpredict/staging/wa-lookup-2026/lookup")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        route = self.path.split("?")[0]
        compressed = False
        if route == "/":
            path = Path(__file__).with_name("wa_lookup.html")
        elif route == "/plans.json":
            path = ROOT / "plans.json"
        elif re.fullmatch("/codes/[A-Z0-9_]{1,16}[.]json[.]gz", route):
            path = ROOT / route[1:]
            compressed = True
        else:
            self.send_error(404)
            return
        if not path.is_file() or path.resolve() != path:
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8" if route == "/" else "application/json",
        )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'",
        )
        self.send_header("Cache-Control", "no-store")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        print("http://127.0.0.1:8765/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

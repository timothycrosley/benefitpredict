"""Serve the site locally with a local copy of a data release.

Usage: python3 scripts/serve_preview.py RELEASE_WEBSITE_DIR [PORT]

Serves site/ at http://127.0.0.1:PORT/ and maps /releases/<version>/WA/ (the
version named in site/wa/codes/release.js) to RELEASE_WEBSITE_DIR, so pages
that read the R2 release on benefitpredict.org read the same files locally.
Binds to localhost only.
"""

import functools
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"


class Handler(SimpleHTTPRequestHandler):
    release_prefix = ""
    release_dir = Path()

    def translate_path(self, path):
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith(self.release_prefix):
            target = (self.release_dir / clean[len(self.release_prefix):]).resolve()
            if self.release_dir in target.parents or target == self.release_dir:
                return str(target)
            return str(self.release_dir / "__outside__")
        return super().translate_path(path)


def main():
    release_dir = Path(sys.argv[1]).resolve()
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
    version = re.search(r'version: "([^"]+)"', (SITE / "wa/codes/release.js").read_text()).group(1)
    Handler.release_prefix = f"/releases/{version}/WA/"
    Handler.release_dir = release_dir
    handler = functools.partial(Handler, directory=str(SITE))
    print(f"http://127.0.0.1:{port}/wa/codes/  ({Handler.release_prefix} -> {release_dir})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    main()

"""Serve the local static site and release candidates without publication."""
import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import urlsplit

if __package__:
    from .medicare import OUT
else:
    from medicare import OUT


class Preview(SimpleHTTPRequestHandler):
    def end_headers(self):
        # HTML and its modules change together while reviewing a branch. Ask
        # the server before reusing them, even on a normal browser refresh.
        if not urlsplit(self.path).path.startswith("/releases/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def translate_path(self, path):
        url = urlsplit(path).path
        if url in ("/releases/medicare-2027.1/US/fees.json", "/releases/medicare-2027.1/US/care.json"):
            return str(OUT.with_name(Path(url).name))
        # The offline package also uses the separate, released code and cash
        # partitions. Keep unrelated files on the private volume inaccessible.
        lookup = re.fullmatch(
            r"/releases/wa-2026\.12\.16\.2/WA/(index|[a-z-]+/(?:plans|part-[a-p]))\.json\.gz", url
        )
        if lookup:
            stem = lookup[1]
            root = (Path("build/wa-cash/r2/WA") if stem.startswith("cash/") else
                    Path("/mnt/benefitpredict/staging/wa-latest/wa-codes/website")).resolve()
            candidate = (root / (stem + ".json.gz")).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return str(candidate)
        prefix = "/releases/wa-site-2026.12.18.1/WA/"
        if url.startswith(prefix):
            root = Path("build/wa-site-r2/WA").resolve()
            candidate = (root / url[len(prefix):]).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return str(candidate)
        return super().translate_path(path)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory="site", **kwargs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=int, metavar="PORT")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.serve or 8137), Preview) as server:
        server.serve_forever()

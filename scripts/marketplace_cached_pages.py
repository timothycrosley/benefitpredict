"""Replay four pinned parity20 landing pages. No network calls or price evidence."""

import csv
import hashlib
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from scripts.wa_storage import ROOT

CACHE = ROOT / "raw/parity20"
OH = "https://www.amerihealthcaritasnext.com/oh/transparency-in-coverage-2027"
DIRECTORY = "https://www.amerihealthcaritasnext.com/json"
IMPERIAL = "c6b95f9457079e4f4de8dc9acff43dcd4a57d3eff523f5858561a3d6121801fa"
# Two distinct URLs serve the same generic Imperial landing page. Neither
# establishes coverage in either state. Retain each original URL independently.
PINS = {
    OH: (
        "10337OH",
        137158,
        "529889c281e8a0c4f1e4e4f1e73b38804b662b028efd5389889c86319a805def",
    ),
    "https://www.mymedicalshopper.com/mrf/idealcare-by-sendero-sendero-health-plans-inc-idealcare": (
        "71837TX",
        7900,
        "da4298e219d8bfd6539b6e784b07e058a6b31706fb855cf415ba1a478cfae8bb",
    ),
    "https://exchange.imperialhealthplan.com/texas/transparency-in-coverage/": (
        "34826TX",
        56075,
        IMPERIAL,
    ),
    "https://exchange.imperialhealthplan.com/arizona/transparency-in-coverage/": (
        "85533AZ",
        56075,
        IMPERIAL,
    ),
}


class _Directory(HTMLParser):
    """Only the literal issuer directory anchor was reviewed in this batch."""

    found = False

    def handle_starttag(self, tag, attrs):
        if tag == "a" and [v for k, v in attrs if k == "href"] in (
            ["/json"],
            [DIRECTORY],
        ):
            self.found = True


def _restricted(db, url):
    return (
        db.execute(
            """select 1 from attempts where url in (?,?)
           and (reason='access restriction' or status in (401,403,407,429,451)) limit 1""",
            (url, urljoin(url, "/robots.txt")),
        ).fetchone()
        is not None
    )


def _read(url, row):
    prefix, size, digest = PINS[url]
    name = f"{prefix}-{hashlib.sha256(url.encode()).hexdigest()[:16]}"
    path = CACHE / name
    if any(
        row.get(key) != value
        for key, value in {
            "name": name,
            "path": str(path),
            "source": url,
            "bytes": str(size),
            "sha256": digest,
            "batch": "issuer",
            "status": "html",
            "check": "html",
        }.items()
    ):
        raise ValueError(f"Unexpected ledger metadata for {prefix}")
    if path.resolve() != path or not path.is_file() or path.stat().st_size != size:
        raise ValueError(f"Missing or changed cached page for {prefix}")
    with path.open("rb") as f:
        body = f.read(size + 1)
    if len(body) != size or hashlib.sha256(body).hexdigest() != digest:
        raise ValueError(f"Cached page checksum mismatch for {prefix}")
    html = body.decode("utf-8").strip()
    if not html.lower().endswith("</html>") or re.search(
        "access denied|captcha|verify you are human", html, re.IGNORECASE
    ):
        raise ValueError(f"Invalid cached HTML for {prefix}")
    return html


def replay_cached(db, build):
    """Call under the discovery reservation, using a private candidate DB.

    The original ledger does not attest the download date. Leave it unknown
    and never create network attempts or recency credit from a local replay.
    """
    rows = {}
    with (Path(build) / "parity20/manifest.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        for row in csv.DictReader(stream):
            url = row["source"]
            if url in PINS:
                if url in rows:
                    raise ValueError("Duplicate cached page ledger row")
                rows[url] = row
    if rows.keys() != PINS.keys():
        raise ValueError("Missing cached page ledger rows")
    pages = []
    links = []
    for url, (_, size, sha) in PINS.items():
        if _restricted(db, url):
            continue
        body = _read(url, rows[url])
        pages.append((url, sha, size))
        if url == OH and not _restricted(db, DIRECTORY):
            parser = _Directory()
            parser.feed(body)
            parser.close()
            if parser.found:
                links.append((url, DIRECTORY, sha))
    with db:
        db.execute("""create table if not exists cached_page(
            url primary key,sha,bytes) without rowid""")
        db.execute("""create table if not exists page_review(
            parent,url,sha,decision,primary key(parent,url,sha)) without rowid""")
        # Withdraw stale local leads if a new refusal was recorded.
        db.executemany("delete from cached_page where url=?", ((url,) for url in PINS))
        db.execute(
            """delete from page_review where parent=? and url=? and sha=?
                      and decision='review portal'""",
            (OH, DIRECTORY, PINS[OH][2]),
        )
        db.executemany("insert into cached_page values(?,?,?)", pages)
        db.executemany(
            "insert or ignore into page_review values(?,?,?,'review portal')", links
        )
    return {
        "cached_pages": len(pages),
        "distinct_bodies": len({sha for _, sha, _ in pages}),
        "restricted_pages": len(PINS) - len(pages),
        "portal_links": len(links),
    }

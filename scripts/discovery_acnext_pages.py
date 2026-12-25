"""Offline issuer page cross-check. No linked file is fetched."""

import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

from scripts.discovery_rates import require

PAGES = dict(
    [
        [
            "in",
            "https://www.amerihealthcaritasnext.com/in/members/find-a-provider-or-pharmacy",
        ],
        [
            "oh",
            "https://www.amerihealthcaritasnext.com/oh/members/find-a-provider-or-pharmacy",
        ],
        [
            "de",
            "https://www.amerihealthcaritasnext.com/de/members/find-a-provider-or-pharmacy",
        ],
        [
            "la",
            "https://www.amerihealthcaritasnext.com/la/members/find-a-provider-or-pharmacy",
        ],
        [
            "nc",
            "https://www.amerihealthcaritasnext.com/nc/members/find-a-provider-or-pharmacy",
        ],
        [
            "fl",
            "https://www.amerihealthcaritasnext.com/fl/members/find-a-provider-or-pharmacy",
        ],
        ["sc", "https://www.firstchoicenext.com/members/find-a-provider-or-pharmacy"],
    ]
)


def extract(state, page):
    lines = page.splitlines()
    rules = [
        i for i, t in enumerate(lines) if t.startswith("<p>") and "Signature plan" in t
    ]
    require(len(rules) == 1, "Ambiguous rule")
    i = rules[0]
    rule = " ".join(re.sub("<[^>]+>", "", lines[i]).split())
    require(
        re.search(
            r"Signature plan, the four-tier formulary applies to you\. If you have any other plan, the six-tier formulary applies\.",
            rule,
        ),
        "Check tiers",
    )
    result = {"rule_line": i + 1, "Signature": 4, "other": 6}
    for name, pattern in [
        ("update", "jan-1-2027-formulary-update"),
        ("four", state + "-4-tier-formulary-jan-2027"),
        ("six", state + "-6-tier-formulary-jan-2027"),
    ]:
        hits = [
            (j, t)
            for j, t in enumerate(lines)
            if pattern in t and 'href="/content/dam/' in t and "January 1, 2027" in t
        ]
        require(len(hits) == 1 and i < hits[0][0] < i + 80, "Review date and link")
        j, t = hits[0]
        [path] = re.findall(
            r'href="(/content/dam/[^"]*'
            + pattern
            + r'\.pdf\.coredownload\.inline\.pdf)"',
            t,
        )
        result[name] = {"line": j + 1, "url": urljoin(PAGES[state], path)}
    return result


def replay(folder):
    logs = [json.loads(x) for x in (folder / "capture.jsonl").read_text().splitlines()]
    out = {}
    for state, url in PAGES.items():
        [row] = [x for x in logs if x["url"] == url]
        b = (folder / (state + ".html")).read_bytes()
        require(
            row["status"] == 200
            and len(b) == row["read"]
            and hashlib.sha256(b).hexdigest() == row["sha256"],
            "Changed capture",
        )
        out[state] = {**row, **extract(state, b.decode("utf-8"))}
    return out


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), sort_keys=True, indent=2))

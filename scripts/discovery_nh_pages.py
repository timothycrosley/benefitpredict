"""Map NH formulary pages without emitting request parameters or reading full lists."""

import hashlib
import json
import sqlite3
from urllib.parse import parse_qs, urlsplit

from scripts.discovery_rates import digest, require
from scripts.discovery_rx_overlap import DB
from scripts.wa_storage import ROOT

BASE = ROOT / "raw/parity20"
INDEX = BASE / "mr59025NH-eb15f9ffbd65dba3"
PIN = "3008ff76f7f22e7c09e4362bf7d919bb6b8802bcb6083deb10731feff8136a03"
SANITIZED = "https://www.harvardpilgrim.org/cmsjson/rest/drugs.json"


def links(urls):
    pages = {}
    for url in urls:
        p = urlsplit(url)
        require(p._replace(query="").geturl() == SANITIZED, "Unexpected directory")
        [k] = parse_qs(p.query)["page"]
        n = int(k)
        name = "drug-" + hashlib.sha256(url.encode()).hexdigest()[:16]
        require(n not in pages and name not in pages.values(), "Collision")
        pages[n] = name
    require(set(pages) == set(range(1, 5)), "Page gap")
    return pages


def edge(path):
    with path.open("rb") as f:
        head = f.read(16384)
        f.seek(-16384, 2)
        tail = f.read()
    require(head.startswith(b"[{") and tail.rstrip().endswith(b"]"), "Review wrapping")
    first = json.JSONDecoder().raw_decode(head[1:].decode("utf-8", "replace"))[0]
    last = json.loads(tail[tail.rindex(b'{"rxnorm_id"') :].rstrip()[:-1])
    return [first, last]


def report(db):
    require(digest(INDEX) == PIN, "Index drift")
    pages = links(json.loads(INDEX.read_bytes())["formulary_urls"])
    out = {}
    seen = set()
    for n, name in sorted(pages.items()):
        sha, size, num = db.execute(
            "select declared_sha,bytes,records from directory_file where name=? and url=? and kind='rx'",
            (name, SANITIZED),
        ).fetchone()
        f = BASE / name
        require(
            f.stat().st_size == size and num == (981 if n == 4 else 1000), "Page size"
        )
        ids = {
            x[0]
            for x in db.execute(
                "select plan from directory_lead where name=? and year=2027", (name,)
            )
        }
        require(len(ids) == 9, "Check plans")
        edges = []
        for r in edge(f):
            code = r["rxnorm_id"]
            require(code not in seen, "Duplicate endpoint")
            seen.add(code)
            terms = [a for a in r["plans"] if 2027 in a["years"]]
            require(
                len(terms) == 9
                and {a["plan_id"] for a in terms if a["plan_id_type"] == "HIOS-PLAN-ID"}
                == ids,
                "Endpoint assignment",
            )
            edges.append(
                {
                    "rxnorm": code,
                    "tiers": {a["plan_id"]: a.get("drug_tier") for a in terms},
                }
            )
        out[n] = {"file": name, "manifest_sha": sha, "records": num, "edges": edges}
    return {
        "index_sha": PIN,
        "url": SANITIZED,
        "pages": out,
        "limits": "Publisher page order and boundary records only. Interior consistency, complete coverage, effective drug terms and per-plan tier equivalence not tested.",
    }


if __name__ == "__main__":
    with sqlite3.connect(DB.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        print(json.dumps(report(db), sort_keys=True, indent=2))

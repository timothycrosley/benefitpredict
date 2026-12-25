"""Compare individual rate links across variants without copying group URLs."""

import json
import os
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from scripts.discovery_market_scope import DB, sha
from scripts.discovery_rates import require

PIN = "7c90b80f744cfe415d7ab8be98b3ffcb82467caea963788fdecda141e8b937f1"


def conflicts(m):
    for pin, entry in m["inputs"].items():
        variants = defaultdict(lambda: defaultdict(set))
        for row in entry.get("rows", []):
            if (
                str(row["market"]).casefold() != "individual"
                or str(row["kind"]).casefold() != "hios"
            ):
                continue
            pid = row["plan"]
            links = m["link_sets"][row["link_set"]]
            if links:
                variants[pid[:14]][pid[14:].lstrip("-") or "base"].update(links)
        for pid, by in variants.items():
            anchor = by.get("01", by.get("base", set()))
            if not anchor or any(v != anchor for v in by.values()):
                yield {
                    "index": pin,
                    "plan": pid,
                    "anchor": "01" if "01" in by else "base" if "base" in by else None,
                    "variants": {
                        v: {
                            "count": len(s),
                            "additional": sorted(s - anchor),
                            "missing": sorted(anchor - s),
                        }
                        for v, s in by.items()
                    },
                }


def report(db, m):
    rows = list(conflicts(m))
    for r in rows:
        if r["anchor"] is None:
            continue
        extra = {u for a in r["variants"].values() for u in a["additional"]}
        if extra:
            r["retained_extra"] = {
                sha(url.encode()): pin
                for url, pin in db.execute(
                    "select r.url,s.sha from routes r join source s using(url) where plan=? and basis='exact'",
                    (r["plan"],),
                )
                if sha(url.encode()) in extra
            }
    return rows


if __name__ == "__main__":
    os.umask(0o077)
    raw = Path("build/market-links.json").read_bytes()
    require(sha(raw) == PIN, "input drift")
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        rows = report(db, json.loads(raw))
    print(
        len(rows),
        [(r["plan"], len(r.get("retained_extra", {}))) for r in rows if r["anchor"]],
    )
    with Path("build/variant-routes.json").open("x") as f:
        json.dump(rows, f, sort_keys=True)

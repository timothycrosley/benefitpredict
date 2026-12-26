"""Retained small insurer index checks, preserving exact variant and market."""

import gzip
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from scripts.discovery_rates import require

ROOT = Path("/mnt/benefitpredict")
DB = ROOT / "staging/national-coverage/review-szr868bk/inventory.sqlite"
CAP = 8000000


def sha(b):
    return hashlib.sha256(b).hexdigest()


def payload(f, pin):
    if f.suffix == ".zst":
        from compression import zstd

        with zstd.open(f) as h:
            b = h.read(CAP + 1)
        if len(b) > CAP:
            raise ValueError("large decoded")
        require(sha(b) == pin, "unconfirmed decoded pin")
    else:
        require(sha(f.read_bytes()) == pin, "unconfirmed archive pin")
        if f.suffix == ".zip":
            with ZipFile(f) as z:
                require(
                    len(z.infolist()) == 1 and z.infolist()[0].file_size <= CAP,
                    "zip scope",
                )
                b = z.read(z.namelist()[0])
        elif f.suffix == ".gz":
            with gzip.open(f) as h:
                b = h.read(CAP + 1)
        else:
            raise ValueError("unrecognized")
    require(len(b) <= CAP, "large decoded")
    return json.loads(b)


def audit(doc, plans):
    rows = []
    counts = Counter()
    for j, item in enumerate(doc["reporting_structure"]):
        for k, a in enumerate(item["reporting_plans"]):
            market = a.get("plan_market_type")
            counts[str(market)] += 1
            pid = a.get("plan_id")
            if (
                not isinstance(pid, str)
                or not re.fullmatch(r"\d{5}[A-Z]{2}\d{7}(?:-?\d{2})?", pid)
                or pid[:14] not in plans
            ):
                continue
            links = [
                sha(u["location"].encode())
                for u in item.get("in_network_files") or []
                if isinstance(u.get("location"), str)
            ]
            rows.append(
                {
                    "structure": j,
                    "position": k,
                    "plan": pid,
                    "kind": a.get("plan_id_type"),
                    "market": market,
                    "links": links,
                }
            )
    return {
        "updated": doc.get("last_updated_on"),
        "version": doc.get("version"),
        "counts": counts,
        "rows": rows,
    }


def review(i):
    root = ROOT / "archive/blobs"
    targets = defaultdict(list)
    for plan, county, basis, services in i.execute(
        "select plan,county,basis,services from current_basket order by plan,county"
    ):
        targets[plan].append([county, basis, services])
    entries = {}
    total = 0
    for pin, url in i.execute(
        "select sha,url from insurer_index where length(sha)=64 order by sha,url"
    ):
        if pin in entries or not re.fullmatch("[0-9a-f]{64}", pin):
            continue
        matches = list((root / pin[:2]).glob(pin + ".*"))
        if len(matches) != 1:
            continue
        f = matches[0]
        n = f.stat().st_size
        if n >= 150000:
            continue
        total += n
        require(total < 4000000, "budget")
        entry = entries[pin] = {
            "file": f.name,
            "url": url.split("?")[0].split("#")[0],
            "size": n,
        }
        try:
            entry.update(audit(payload(f, pin), targets))
        except (
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            OSError,
            EOFError,
        ) as e:
            entry["skipped"] = type(e).__name__
            continue
        bad = {
            a["plan"][:14]
            for a in entry["rows"]
            if str(a["market"]).casefold() == "group" and a["links"]
        }
        if bad:
            print(
                pin[:10],
                entry["updated"],
                len(bad),
                sum(len(targets[k]) for k in bad),
                entry["counts"],
            )
    keep = {a["plan"][:14] for e in entries.values() for a in e.get("rows", [])}
    print(
        total,
        len(entries),
        Counter(e.get("skipped") for e in entries.values()),
        len(keep),
    )
    return {
        "database": str(DB),
        "inputs": entries,
        "columns": ["county", "basis", "services"],
        "matched": {k: targets[k] for k in sorted(keep)},
    }


def compact(data):
    refs = {}
    for entry in data["inputs"].values():
        for row in entry.get("rows", []):
            links = row.pop("links")
            key = sha(json.dumps(links).encode())
            refs[key] = links
            row["link_set"] = key
    return {**data, "link_sets": refs}


if __name__ == "__main__":
    os.umask(0o077)
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro&immutable=1", uri=True)) as i:
        data = review(i)
    with Path("build/market-links.json").open("x") as out:
        json.dump(compact(data), out, sort_keys=True)

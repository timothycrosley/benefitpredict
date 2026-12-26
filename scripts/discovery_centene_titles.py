"""Cross-check Centene product titles against a frozen exchange plan roster."""

import csv
import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

from scripts.discovery_ga import GRID, PINS, PLANS, TIC, TIC_SHA, digest, require
from scripts.wa_storage import ROOT

DIR = Path("build/discovery-ambetter")


def classify(pid, title, filing, refs, reverse):
    key = (pid[:10], title)
    links = refs.get(key, [])
    if len(links) != 1 or len(reverse[key]) != 1:
        return "missing" if not links else "ambiguous"
    if filing is None or filing.replace("$", "") != title.replace("$", ""):
        return "filing conflict"
    if len(links[0]["files"]) != 1:
        return "route conflict"
    return "product and title only"


def run():
    for f in ("grid.csv", "plans.json"):
        require(digest(DIR / f) == PINS[f], "Roster drift")
    blob = ROOT / "archive/blobs/e8" / (TIC_SHA + ".json.zst")
    with zstd.open(blob, "rb") as f:
        raw = f.read(10000000)
    require(hashlib.sha256(raw).hexdigest() == TIC_SHA, "Index drift")
    refs = defaultdict(list)
    for j, s in enumerate(json.loads(raw)["reporting_structure"]):
        for k, p in enumerate(s["reporting_plans"]):
            product = p["plan_id"]
            prefix = "Ambetter " + product[5:7] + " "
            if (
                p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "hios"
                and len(product) == 10
                and p["plan_name"].startswith(prefix)
            ):
                refs[product, p["plan_name"][len(prefix) :]].append(
                    {
                        "structure": j,
                        "plan_index": k,
                        "files": [v["location"] for v in s["in_network_files"]],
                    }
                )
    with (DIR / "grid.csv").open() as f:
        ids = [
            r["HiosID"][:14] for r in csv.DictReader(f) if r["HiosID"].endswith("-01")
        ]
    plans = {}
    reverse = defaultdict(list)
    for r in json.loads((DIR / "plans.json").read_bytes()):
        if 2027 not in r["years"]:
            continue
        pid = r["plan_id"]
        require(
            len(pid) == 14
            and pid not in plans
            and r["plan_id_type"] == "HIOS-PLAN-ID"
            and r["network"] == [{"network_tier": "PREFERRED"}],
            "Roster",
        )
        plans[pid] = r
        reverse[pid[:10], r["marketing_name"]].append(pid)
    require(set(plans) == set(ids) and len(plans) == len(ids) == 542, "Grid")
    inventory = ROOT / "reports/national-discovery/inventory.sqlite"
    db = sqlite3.connect(inventory.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        filing = {
            pid: (name, sub)
            for pid, name, sub in db.execute("select plan,name,submission from filing")
            if pid in plans
        }
        counts = {
            p: (n, g)
            for p, n, g in db.execute(
                "select plan,count(*),sum(current_services=0) from current_basket group by plan"
            )
            if p in plans
        }
    finally:
        db.close()
    result = {}
    for pid, r in sorted(plans.items()):
        title = r["marketing_name"]
        fn, sub = filing.get(pid, (None, None))
        k = pid[:10], title
        result[pid] = {
            "title": title,
            "years": r["years"],
            "product": pid[:10],
            "filing": fn,
            "submission": sub,
            "peers": sorted(reverse[k]),
            "links": refs.get(k, []),
            "decision": classify(pid, title, fn, refs, reverse),
            "listings_gaps": counts.get(pid),
        }
    return {
        "checked": "2026-12-25",
        "inputs": {GRID: PINS["grid.csv"], PLANS: PINS["plans.json"], TIC: TIC_SHA},
        "rows": result,
        "scope": "Index rows identified by zero-based offsets. Directory gives 14-character plans. Disclosure gives products only. Dollar signs ignored only for filing comparison. Earlier inventory counts for prioritization only, never new direct bindings or evidence of geography, payment or year continuity.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    r = run()
    p = DIR / "titles.json"
    with p.open("x") as f:
        json.dump(r, f, indent=2, sort_keys=True)
    print(digest(p), Counter(a["decision"] for a in r["rows"].values()))
    for state in ("TX", "SC", "MO"):
        rows = [a for k, a in r["rows"].items() if k[5:7] == state]
        print(
            state,
            Counter(a["decision"] for a in rows),
            sum(x["listings_gaps"][1] for x in rows),
        )

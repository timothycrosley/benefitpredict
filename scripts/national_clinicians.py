"""Keep provider directory evidence tied to a plan year, NPI and practice location."""

import argparse
import csv
import gzip
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ijson
from national_rx import US, download, filename

URLS = Path(__file__).with_suffix(".txt").read_text().splitlines()


def street(value):
    return re.sub("[^A-Z0-9]", "", value.upper())


def extract(path, plans, override=False):
    out = path.with_suffix(".oregon.csv.gz" if override else ".csv.gz")
    if out.exists() and out.stat().st_mtime > path.stat().st_mtime:
        return
    temp = out.with_suffix(".part")
    with path.open("rb") as src, gzip.open(temp, "wt", compresslevel=1) as dest:
        writer = csv.writer(dest)
        for row in ijson.items(src, "item"):
            if not isinstance(row, dict):
                continue
            npi = str(row.get("npi", ""))
            if not npi.isdigit() or len(npi) != 10 or not row.get("name"):
                continue
            matches = set()
            for p in row.get("plans") or []:
                pid = p.get("plan_id")
                if pid in plans and str(plans[pid]) in map(str, p.get("years") or []):
                    matches.add(pid + "@27" if override else pid)
            if not matches:
                continue
            for address in row.get("addresses") or []:
                state = str(address.get("state")).upper()
                z = str(address.get("zip"))[:5]
                ids = sorted(p for p in matches if p[5:7] == state)
                line = street(address.get("address") or "")
                if ids and z.isdigit() and len(z) == 5 and line:
                    writer.writerow([npi, z, line, *ids])
    temp.replace(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    directory = args.cache / "providers"
    directory.mkdir(parents=True, exist_ok=True)
    if args.download:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda url: download(directory, url), URLS))
    plans = {}
    for path in (US / "data").glob("??/*.json"):
        obj = json.loads(path.read_text())
        plans.update({p["id"]: obj["year"] for p in obj["plans"]})
    oregon = {
        p["id"]: 2027
        for path in (US / "data/OR27").glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
    }
    for url in URLS:
        path = filename(directory, url)
        if path.exists():
            print("Checking", url, flush=True)
            extract(path, plans)
            if "providers-OR" in url:
                extract(path, oregon, True)
        else:
            print("Missing", url, flush=True)

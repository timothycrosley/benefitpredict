"""Attach exact HIOS year matches to local NPPES retail pharmacy sites."""

import argparse
import csv
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ijson
from national_rx import US, download, filename

SOURCES = Path(__file__).with_suffix(".txt").read_text().splitlines()


def normalized(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


def build(cache):
    lookup = {}
    with (cache / "pharmacies.csv").open() as f:
        for state, z, name, address, city, phone, npi in csv.reader(f):
            lookup[npi] = (state, z, normalized(address), normalized(phone))
    plans = {
        p["id"]
        for path in (US / "data").glob("??/*.json")
        for p in json.loads(path.read_text())["plans"]
        if p.get("ehb")
    }
    links = defaultdict(set)
    for url in SOURCES:
        path = filename(cache / "networks", url)
        if not path.exists():
            print("Missing", url, flush=True)
            continue
        with path.open("rb") as f:
            for item in ijson.items(f, "item"):
                npi = str(item.get("npi"))
                if npi not in lookup:
                    continue
                state, z, street, phone = lookup[npi]
                if not any(
                    a.get("state") == state
                    and str(a.get("zip"))[:5] == z
                    and (
                        (street and normalized(a.get("address") or "") == street)
                        or (
                            len(phone) == 10
                            and normalized(str(a.get("phone"))) == phone
                        )
                    )
                    for a in item.get("addresses", [])
                ):
                    continue
                for plan in item.get("plans", []):
                    pid = plan.get("plan_id")
                    if (
                        pid in plans
                        and pid[5:7] == state
                        and "2027" in map(str, plan.get("years") or [])
                    ):
                        links[npi].add(pid)
        print(url, len(links), flush=True)
    (cache / "listed.json").write_text(
        json.dumps({k: sorted(v) for k, v in links.items()})
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    if args.download:
        (args.cache / "networks").mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda url: download(args.cache / "networks", url), SOURCES))
    build(args.cache)

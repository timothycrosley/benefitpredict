"""Attach exact HIOS year matches to local NPPES retail pharmacy sites."""

import argparse
import csv
import gzip
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ijson
from national_address import street_keys
from national_rx import SANFORD_PHARMACIES, US, download, filename

SOURCES = Path(__file__).with_suffix(".txt").read_text().splitlines()


def normalized(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


def build(cache):
    lookup = {}
    with (cache / "pharmacies.csv").open() as f:
        for state, z, name, address, city, phone, npi in csv.reader(f):
            lookup[npi] = (state, z, set(street_keys(address)), normalized(phone))
    plans = {}
    for path in (US / "data").glob("??/*.json"):
        data = json.loads(path.read_bytes())
        plans.update({p["id"]: data["year"] for p in data["plans"]})
    current = {
        p["id"]
        for path in (US / "data").glob("??27/*.json")
        for p in json.loads(path.read_bytes())["plans"]
    }
    links = defaultdict(set)
    for url in SOURCES:
        path = filename(cache / "networks", url)
        if not path.exists() and path.with_suffix(".json.gz").exists():
            path = path.with_suffix(".json.gz")
        if not path.exists():
            print("Missing", url, flush=True)
            continue
        with gzip.open(path) if path.suffix == ".gz" else path.open("rb") as f:
            for item in ijson.items(f, "item"):
                if url == SANFORD_PHARMACIES and "PHARMACY" not in (
                    item.get("facility_type") or []
                ):
                    continue
                npi = str(item.get("npi"))
                if npi not in lookup:
                    continue
                state, z, street, phone = lookup[npi]
                if not any(
                    a.get("state") == state
                    and str(a.get("zip"))[:5] == z
                    and (
                        (
                            street
                            and not street.isdisjoint(
                                street_keys(a.get("address") or "")
                            )
                        )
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
                        pid in current
                        and pid[5:7] == state
                        and "2027" in map(str, plan.get("years") or [])
                    ):
                        links[npi].add(pid + "@27")
                    if (
                        pid in plans
                        and pid[5:7] == state
                        and str(plans[pid]) in map(str, plan.get("years") or [])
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

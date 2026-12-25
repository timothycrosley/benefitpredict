"""Extract only exact preferred Oscar memberships for the approved target NPIs."""

import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import ijson

from scripts.discovery_oscar import DIR, RAW, bridge
from scripts.discovery_rates import digest, require
from scripts.discovery_sc import DATA

PROVIDERS = {
    "OH": (
        "provider-d79b6faeaaa501af",
        21,
        "b5aa999654a13a06f91f95e148811d72a00af7aee9797667449716ef1d31e8b9",
        "b3fb1462aa1d7d87044973c243cb7ed22b428f014e5ce15f68a1124ad3c7b78b",
    ),
    "TN": (
        "provider-7b6b67fb199b8be6",
        28,
        "11aa8a73c26b4aae618f7379d5d0782f3949170b1172a8722195bd52fcc858ee",
        "355dd525c210a7202f1f6b3dc325a498f1de01e85e5e748cdddda1c3928b8704",
    ),
}


class Checked:
    def __init__(self, stream):
        self.stream = stream
        self.sha = hashlib.sha256()

    def read(self, size):
        chunk = self.stream.read(size)
        self.sha.update(chunk)
        return chunk


def preferred(item, plans):
    return sorted(
        {
            p["plan_id"]
            for p in item["plans"]
            if p["plan_id_type"] == "HIOS-PLAN-ID"
            and p["plan_id"] in plans
            and p["network_tier"] == "PREFERRED"
            and 2027 in p["years"]
        }
    )


def capture(st, plans, directory):
    file, part, sha, pin = PROVIDERS[st]
    path = DIR / (st + "_targets.csv")
    require(digest(path) == pin, "Target drift")
    with path.open() as stream:
        targets = {
            (r["npi"], r["postal"]) for r in csv.DictReader(stream) if r["state"] == st
        }
    npis = {n for n, _ in targets}
    url = f"https://d3ul0st9g52g6o.cloudfront.net/ffm/providers_{part}.json"
    require(url in directory["provider_urls"], "Provider index changed")
    sites = []
    with (RAW / file).open("rb") as src:
        reader = Checked(src)
        for num, item in enumerate(ijson.items(reader, "item"), 1):
            if item["npi"] not in npis or item["type"] != "INDIVIDUAL":
                continue
            ids = preferred(item, plans)
            if not ids:
                continue
            for a in item["addresses"]:
                postal = a["zip"][:5]
                if a["state"] != st or (item["npi"], postal) not in targets:
                    continue
                sites.append(
                    {
                        "state": st,
                        "npi": item["npi"],
                        "as_of": item["last_updated_on"],
                        "city": a["city"],
                        "postal": postal,
                        "street": a["address"],
                        "suite": a.get("address_2") or "",
                        "tier": "PREFERRED",
                        "year": 2027,
                        "plans": ids,
                        "scope": "INDIVIDUAL",
                        "row": num,
                        "accepting": item["accepting"],
                        "specialty": item["specialty"],
                    }
                )
        require(reader.sha.hexdigest() == sha, "Changed roster")
    print(
        st,
        len(sites),
        len({s["npi"] for s in sites}),
        Counter(x["as_of"] for x in sites),
        flush=True,
    )
    return {
        "source": url,
        "file": file,
        "sha256": sha,
        "target_sha256": pin,
        "sites": sites,
    }


def run():
    os.umask(0o077)
    index = Path("build/discovery-sc/issuer.json")
    require(digest(index) == DATA["issuer.json"][1], "Directory hash")
    mapping = bridge()
    directory = json.loads(index.read_bytes())
    states = {
        st: capture(st, m["plans"], directory) for st, m in mapping["states"].items()
    }
    result = {"checked": "2026-12-25", "index": DATA["issuer.json"], "states": states}
    p = DIR / "preferred.json"
    with p.open("x") as f:
        f.write(json.dumps(result, sort_keys=True) + "\n")
    print(digest(p))


if __name__ == "__main__":
    run()

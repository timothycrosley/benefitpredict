"""Replay selected professional terms from pinned original Centene documents."""

import hashlib
import json
from collections import defaultdict
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_centene_ranges import (
    ADDRESSES,
    DIR,
    PROOF,
    digest,
    load,
    require,
)
from scripts.wa_storage import ROOT


def references(events, targets, bills):
    active = None
    head = {}
    found = defaultdict(list)
    labels = defaultdict(list)
    for key, event, value in events:
        if key == "provider_references" and event == "end_array":
            return head, found, labels
        if key in {
            "last_updated_on",
            "reporting_entity_name",
            "version",
            "reporting_entity_type",
        }:
            head[key] = value
        if key == "provider_references.item" and event == "start_map":
            active = None
        if key == "provider_references.item.provider_group_id":
            active = value if value in targets else None
        if active is None:
            continue
        if key == "provider_references.item.network_name.item":
            labels[active].append(value)
        if key == "provider_references.item.provider_groups.item":
            if event == "start_map":
                selected = set()
                info = {}
            elif event == "end_map":
                for n in selected:
                    if (
                        info.get("type") == "ein"
                        and (info.get("value"), info.get("business_name", "").strip())
                        in bills[active, n]
                    ):
                        found[active, n].append(True)
                    else:
                        found[active, n].append(False)
        if (
            key == "provider_references.item.provider_groups.item.npi.item"
            and value in targets[active]
        ):
            selected.add(value)
        if key.startswith("provider_references.item.provider_groups.item.tin."):
            info[key.split(".")[-1]] = value
    raise ValueError("No provider references")


class Source:
    def __init__(self, f):
        self.f = f
        self.h = hashlib.sha256()

    def read(self, n):
        data = self.f.read(n)
        self.h.update(data)
        return data


def scan(db, meta, links, *, updated="2026-12-02", system="CPT"):
    sha = meta["sha256"]
    raw = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    targets = defaultdict(set)
    codes = set()
    for a in links.values():
        term = a["term"]
        targets[term["provider_group_id"]].add(int(a["site"]["npi"]))
        codes.add(term["billing_code"])
    bills = defaultdict(set)
    for gid, n, tin, bn in db.execute(
        "select provider_group_id,npi,tin,business_name from read_parquet(?) where provider_group_id in (from unnest(?))",
        [str(Path(meta["source"]) / "providers.parquet"), list(targets)],
    ).fetchall():
        if int(n) in targets[gid]:
            bills[gid, int(n)].add((tin, bn.strip()))
    matches = defaultdict(list)
    with zstd.open(raw, "rb") as f:
        stream = Source(f)
        events = ijson.parse(stream)
        head, found, labels = references(events, targets, bills)
        require(head["last_updated_on"] == updated, "Date")
        for ordinal, x in enumerate(ijson.items(events, "in_network.item")):
            code = x.get("billing_code")
            if code not in codes or x["billing_code_type"] != system:
                continue
            for j, rate in enumerate(x["negotiated_rates"]):
                for gid in set(rate.get("provider_references", [])).intersection(
                    targets
                ):
                    matches[gid, code].append(
                        {
                            "item": ordinal,
                            "rate": j,
                            "item_fields": sorted(x),
                            "rate_fields": sorted(rate),
                            "arrangement": x.get("negotiation_arrangement"),
                            "prices": [
                                {
                                    k: str(v) if k == "negotiated_rate" else v
                                    for k, v in price.items()
                                    if k
                                    not in {"additional_information", "description"}
                                }
                                for price in rate["negotiated_prices"]
                            ],
                            "price_fields": [
                                sorted(p) for p in rate["negotiated_prices"]
                            ],
                            "conditions": [
                                bool(str(p.get("additional_information", "")).strip())
                                for p in rate["negotiated_prices"]
                            ],
                        }
                    )
        require(stream.h.hexdigest() == sha, "Raw integrity")
    results = {}
    for i, a in links.items():
        t = a["term"]
        g = t["provider_group_id"]
        k = g, int(a["site"]["npi"])
        results[i] = {
            "group": g,
            "single_bill": len(bills[k]) == 1
            and found[k] == [True]
            and next(iter(bills[k]))[1] == t["business_name"],
            "labels": labels[g],
            "raw": matches[g, t["billing_code"]],
        }
    return {"url": meta["url"], "sha256": sha, "header": head, "proof": results}


def run():
    ads = load(DIR / "addresses.json.gz", ADDRESSES)
    data = load(DIR / "dac.json.gz", PROOF)
    geo = DIR / "ranges.json"
    require(
        digest(geo)
        == "9588055f37d760839f4edce5c5d3aea59a311038a2d59285b7375d58ad33793b",
        "Range drift",
    )
    ids = {
        x["primary_index"]
        for x in json.loads(geo.read_bytes())["links"]
        if x["service_review"] != "hold"
    }
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "135MB", "temp_directory": ""}
    ) as db:
        for st in ("KY", "GA"):
            links = {
                i: a
                for i, a in enumerate(data["primary"])
                if i in ids and a["site"]["state"] == st
            }
            meta = ads["panels"][next(iter(links.values()))["panel"]]
            out = scan(db, meta, links)
            path = DIR / (st + "-raw.json")
            with path.open("x") as dest:
                json.dump(out, dest, indent=2, sort_keys=True)
            print(st, digest(path), len(links), flush=True)


if __name__ == "__main__":
    run()

"""Compare linked supplementary files by exact billing code, never assign coverage."""

import gzip
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from scripts.discovery_market_scope import ROOT, sha
from scripts.discovery_rates import require
from scripts.discovery_wellpoint_access import INDEX, PIN, TARGETS

VISION = "560bf1d4934cd377c4fee75513571c5f6077b77b875f931d72d50254afcd747b"


def read(pin):
    raw = (ROOT / "archive/blobs" / pin[:2] / (pin + ".gz")).read_bytes()
    require(sha(raw) == pin, "changed archive")
    return json.loads(gzip.decompress(raw))


def unpack(doc):
    groups = {}
    networks = Counter()
    members = set()
    for g in doc["provider_references"]:
        networks[str(g.get("network_name"))] += 1
        gid = g["provider_group_id"]
        require(gid not in groups, "duplicate reference")
        groups[gid] = set()
        for h in g["provider_groups"]:
            for n in h["npi"]:
                members.add(str(n))
                groups[gid].add((str(n), h["tin"]["type"], str(h["tin"]["value"])))
    terms = defaultdict(lambda: defaultdict(set))
    fields = Counter()
    for row in doc["in_network"]:
        code = row["billing_code"]
        for z in row["negotiated_rates"]:
            for p in z["negotiated_prices"]:
                fields[
                    str(
                        (
                            row["billing_code_type"],
                            p.get("billing_class"),
                            p.get("setting"),
                            p.get("service_code"),
                            p.get("negotiated_type"),
                            p.get("expiration_date"),
                        )
                    )
                ] += 1
                if code in TARGETS:
                    for gid in z["provider_references"]:
                        for n, kind, bill in groups[gid]:
                            terms[code][n].add((kind, bill, p["negotiated_rate"]))
    return (
        members,
        terms,
        {
            "updated": doc["last_updated_on"],
            "networks": networks,
            "fields": fields,
            "members": len(members),
            "items": len(doc["in_network"]),
        },
    )


def compare(a, b):
    result = {}
    for code, people in a.items():
        candidates = {
            n: next(iter(v))
            for n, v in people.items()
            if len(v) == 1
            and next(iter(v))[:2] == ("npi", n)
            and n.isdecimal()
            and len(n) == 10
        }
        overlap = set(candidates) & set(b.get(code, {}))
        result[code] = {
            "same_biller_candidates": len(candidates),
            "overlap": len(overlap),
            "other_terms": sum(b[code][n] != {candidates[n]} for n in overlap),
            "all_schedule_npi_overlap": len(set(people) & set(b.get(code, {}))),
        }
    return result


def run():
    m = json.loads(Path("build/market-links.json").read_bytes())
    e = m["inputs"][INDEX]
    url = (
        e["url"].rsplit("/", 1)[0]
        + "/2026-12-01_wellpoint-vision_in-network-rates.json.gz"
    )
    ids = {
        a["plan"]
        for a in e["rows"]
        if sha(url.encode()) in m["link_sets"][a["link_set"]]
    }
    meds = json.loads(Path("build/wellpoint-access.json").read_bytes())
    require(set(meds["plans"]) <= ids, "missing link")
    ma, a, aa = unpack(read(PIN))
    doc = read(VISION)
    mb, b, bb = unpack(doc)
    bb["codes"] = sorted(
        {
            r["billing_code"]
            for r in doc["in_network"]
            if r["billing_code_type"] in ("CPT", "HCPCS")
        }
    )
    return {
        "medical": aa,
        "vision": bb,
        "vision_url": url,
        "pins": [PIN, VISION],
        "plans": meds["plans"],
        "shared_npi": len(ma & mb),
        "comparison": compare(a, b),
    }


if __name__ == "__main__":
    os.umask(0o077)
    data = run()
    print(data)
    with Path("build/vision-conflicts.json").open("x") as f:
        json.dump(data, f, sort_keys=True)

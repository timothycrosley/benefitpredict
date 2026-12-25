"""Audit issuer-local area keys against retained CMS extracts and canonical inventory."""

import csv
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import REPORT

HERE = Path("build/discovery-ky/rbis")
MANIFEST = HERE / "manifest.json"
HIGHMARK = Path("build/discovery-highmark/audit.json")
PINS = {
    MANIFEST: "f3db83fcf7e7cf93e55ba9a2442ac992d51e2eb714038da09852d79363bf65b4",
    HIGHMARK: "3a22a07f04a4b16e5ebbfd44bcba3cc0b1043f9ada38e16ec12031f2953012e6",
}
KEYS = [
    "service_area",
    "network",
    "network service_area",
    "issuer network",
    "issuer product",
    "issuer service_area",
]


def expansion(key, plans, areas):
    groups = defaultdict(list)
    for pid, p in plans.items():
        groups[tuple(p[k] for k in key.split())].append(pid)
    extras = 0
    collisions = {}
    for fields, ids in groups.items():
        issuers = {plans[i]["issuer"] for i in ids}
        if len(issuers) > 1:
            collisions["/".join(fields)] = sorted(issuers)
        union = set().union(*(areas[i].keys() for i in ids))
        extras += sum(len(union - areas[i].keys()) for i in ids)
        if key == "issuer service_area":
            require(
                all(areas[i] == areas[ids[0]] for i in ids), "Area or ZIP disagreement"
            )
    return {"issuer_collisions": collisions, "hypothetical_extra_pairs": extras}


def centre(payload, plans, areas):
    result = {}
    controls = {("PAN004", "PAS002"): ("AD", 10), ("PAN003", "PAS003"): ("F", 27)}
    for r in payload["links"]:
        if not r["zips"]:
            continue
        i, c = r["hios_id"], r["county"]
        p = plans[i]
        network, area = p["network"], p["service_area"]
        zone, size = controls[network, area]
        z = r["zips"].split()
        require(
            p["issuer"] == r["issuer"] == "33709"
            and c == "42027"
            and r["county_page"] == 142
            and (r["network"], r["service_area"]) == (network, area)
            and payload["plans"][i]["zone"] == zone
            and len(set(z)) == len(z) == size
            and {k: v for k, v in areas[i].items() if v} == {c: r["zips"]},
            "Centre provenance drift",
        )
        d = result.setdefault(
            area, {"network": network, "zone": zone, "zips": z, "plans": []}
        )
        require(d["zips"] == z and i not in d["plans"], "Centre ZIP drift")
        d["plans"].append(i)
    require(
        len(result) == 2
        and all(len(s["plans"]) == 14 for s in result.values())
        and not set(result["PAS002"]["zips"]).intersection(result["PAS003"]["zips"]),
        "Centre scope",
    )
    return result


def review():
    require(all(digest(p) == h for p, h in PINS.items()), "Input drift")
    manifest = json.loads(MANIFEST.read_bytes())

    def read(filename):
        path = HERE / filename
        require(digest(path) == manifest["files"][filename], "Extract drift")
        with path.open() as f:
            yield from csv.DictReader(f)

    states = defaultdict(dict)
    for r in read("plans.csv"):
        s, p = r["state"], r["hios_id"]
        require(
            p[:5] == r["issuer"]
            and p[5:7] == s
            and r["year"] == "2027"
            and p not in states[s],
            "Plan identity drift",
        )
        states[s][p] = r
    areas = defaultdict(dict)
    for r in read("offerings.csv"):
        p, c = r["hios_id"], r["county"]
        plan = states[r["state"]][p]
        require(
            c not in areas[p]
            and bool(r["zips"]) == (r["partial"] == "1")
            and all(
                r[k] == plan[k] for k in ("issuer", "service_area", "network", "year")
            ),
            "Offer drift",
        )
        areas[p][c] = r["zips"]
    payload = json.loads(HIGHMARK.read_bytes())
    require(
        payload["plan_finder"]["sha256"] == manifest["sha256"],
        "Highmark source changed",
    )
    out = {
        "inputs": {str(p): v for p, v in PINS.items()},
        "cms": manifest["sha256"],
        "centre": centre(payload, states["PA"], areas),
        "states": {},
    }
    db = sqlite3.connect(f"file:{REPORT}/inventory.sqlite?mode=ro", uri=True, timeout=2)
    try:
        db.execute("begin")
        for s, plans in states.items():
            prelim = {(i, c) for i in plans for c in areas[i]}
            require(
                len(prelim) == manifest["counts"][s]["offerings"]
                and all(areas[i] for i in plans),
                "Partial inventory",
            )
            active = set(
                db.execute(
                    "select plan,county from canonical_offering where state=?", (s,)
                )
            )
            extra = active - prelim
            out["states"][s] = {
                "plans": len(plans),
                "preliminary_pairs": len(prelim),
                "canonical_key_sha256": hashlib.sha256(
                    json.dumps(sorted(active)).encode()
                ).hexdigest(),
                "shared_pairs": len(prelim & active),
                "outside_plan_finder": Counter(
                    i[:5] for i, c in extra if i not in plans
                ),
                "missing_in_inventory": Counter(i[:5] for i, c in prelim - active),
                "shared_plan_outliers": sorted((i, c) for i, c in extra if i in plans),
                "simulations": {key: expansion(key, plans, areas) for key in KEYS},
            }
    finally:
        db.close()
    return out


if __name__ == "__main__":
    (HERE.parent / "area-dependencies.json").write_text(
        json.dumps(review(), sort_keys=True, indent=2) + "\n"
    )

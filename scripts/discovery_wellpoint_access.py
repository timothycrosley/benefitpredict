"""Private offline Wellpoint supplementary schedule conflict screen."""

import gzip
import json
import os
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from scripts.discovery_market_scope import ROOT, sha
from scripts.discovery_rates import require

PIN = "91f4a7c129ffde142d13c845c594f3477b5a700c8d66c144178ae4705a056e47"
INDEX = "ad660248945364d1713ff04b48ebcde94d8f780832fbcd56a8deb55cb09015bf"
TARGETS = [
    "92004",
    "92014",
    "99202",
    "99203",
    "99204",
    "99205",
    "99212",
    "99213",
    "99214",
    "99215",
]


def tally(groups, terms):
    rates = defaultdict(set)
    bills = defaultdict(set)
    for gid, amount in terms:
        for item in groups[gid]:
            bill = (item["tin"]["type"], str(item["tin"]["value"]))
            for npi in item["npi"]:
                rates[str(npi)].add(amount)
                bills[str(npi)].add(bill)
    stats = Counter()
    for n, values in rates.items():
        if len(values) != 1:
            stats["competing_rates"] += 1
        if len(bills[n]) != 1:
            stats["competing_billers"] += 1
        if len(values) == len(bills[n]) == 1:
            if bills[n] == {("npi", n)} and n.isdecimal() and len(n) == 10:
                stats["same_npi_candidate"] += 1
            else:
                stats["other_single"] += 1
    return {"npis": len(rates), **stats}


def run():
    market = Path("build/market-links.json").read_bytes()
    require(
        sha(market)
        == "7c90b80f744cfe415d7ab8be98b3ffcb82467caea963788fdecda141e8b937f1",
        "review snapshot",
    )
    m = json.loads(market)
    e = m["inputs"][INDEX]
    url = (
        e["url"].rsplit("/", 1)[0]
        + "/2026-12-01_wellpoint-medsurg_in-network-rates.json.gz"
    )
    plans = sorted(
        {
            a["plan"]
            for a in e["rows"]
            if a["market"] == "individual"
            and sha(url.encode()) in m["link_sets"][a["link_set"]]
        }
    )
    raw = (ROOT / "archive/blobs/91" / (PIN + ".gz")).read_bytes()
    require(sha(raw) == PIN, "schedule pin")
    doc = json.loads(gzip.decompress(raw), parse_float=Decimal)
    groups = {
        g["provider_group_id"]: g["provider_groups"]
        for g in doc["provider_references"]
        if g["network_name"] == ["ACCESS NETWORK"]
    }
    require(len(groups) == len(doc["provider_references"]) == 22, "network")
    terms = defaultdict(list)
    for i, r in enumerate(doc["in_network"]):
        code = r["billing_code"]
        if code not in TARGETS:
            continue
        require(
            r["billing_code_type"] == "CPT"
            and str(r["billing_code_type_version"]) == "2026"
            and r["negotiation_arrangement"] == "ffs",
            "code type",
        )
        for j, z in enumerate(r["negotiated_rates"]):
            [gid] = z["provider_references"]
            for k, p in enumerate(z["negotiated_prices"]):
                amount = p["negotiated_rate"]
                require(
                    amount > 0
                    and p
                    == {
                        "setting": "outpatient",
                        "billing_class": "professional",
                        "service_code": ["11"],
                        "expiration_date": "9999-12-31",
                        "negotiated_rate": amount,
                        "negotiated_type": "negotiated",
                    },
                    "scope",
                )
                terms[code].append([gid, str(Decimal(amount).normalize()), i, j, k])
    return {
        "url": url,
        "pin": PIN,
        "index": INDEX,
        "snapshot": doc["last_updated_on"],
        "plans": plans,
        "terms": terms,
        "totals": {
            code: tally(groups, [(g, v) for g, v, *_ in values])
            for code, values in terms.items()
        },
        "hold": "ACCESS NETWORK participation and specific service delivery unverified. Separate vision and medical schedules require conflict checks.",
    }


if __name__ == "__main__":
    os.umask(0o077)
    data = run()
    print(data["plans"], data["totals"])
    with Path("build/wellpoint-access.json").open("x") as out:
        json.dump(data, out, sort_keys=True)

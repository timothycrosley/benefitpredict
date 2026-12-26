"""Recheck Nebraska admission groups, single prices and indexed product routes."""

import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path

import ijson

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

SHA = "3813a2bc0879bad90fb6f0af676249b03382703fdab72a38a6eb1834e156d726"
PROOF = "f6ecdda2af381d93fc2eff4bc2c1e703bc76be4d994d492643faf825b75e7fc0"
SITES = {
    650: ("1427147883", "31055", "NEBRASKA METHODIST HOSPITAL"),
    691: ("1609007525", "31153", "BELLEVUE MEDICAL CENTER"),
}
PRODUCTS = {"73102NE008", "73102NE009"}
CODES = {"0788", "0807"}
ENTITY = "United-Healthcare-Insurance-Company"


def term(items):
    require(len(items) == 1, "Conditional or multiple admission terms")
    p = items[0]
    amount = p["negotiated_rate"] * 100
    require(
        p["billing_class"] == "institutional"
        and p["negotiated_type"] == "negotiated"
        and p["setting"] == "inpatient"
        and p["expiration_date"] == "9999-12-31"
        and not p["service_code"]
        and not p["billing_code_modifier"]
        and p["additional_information"] == ""
        and amount == int(amount)
        and 100 <= amount <= 25000000,
        "Ineligible admission price",
    )
    return int(amount)


def billing(raw):
    seen = set()
    matched = {}
    prices = defaultdict(list)
    with gzip.open(raw) as f:
        for g in ijson.items(f, "provider_references.item"):
            gid = g["provider_group_id"]
            require(
                gid not in seen and g["network_name"] == ["Nebraska Provider Network"],
                "Network or group conflict",
            )
            seen.add(gid)
            for member in g["provider_groups"]:
                for target, (npi, _, name) in SITES.items():
                    if npi in member["npi"]:
                        require(
                            gid == target
                            and len(g["provider_groups"]) == 1
                            and member["npi"] == [npi]
                            and member["tin"]["type"] == "ein"
                            and member["tin"]["business_name"].upper().strip() == name,
                            "Inconsistent billing evidence",
                        )
                        matched[gid] = member["tin"]["value"]
    require(
        matched.keys() == SITES.keys() and len(set(matched.values())) == 2,
        "Missing billing group",
    )
    with gzip.open(raw) as f:
        for r in ijson.items(f, "in_network.item"):
            if r["billing_code_type"] != "MS-DRG" or r["billing_code"] not in CODES:
                continue
            for part in r["negotiated_rates"]:
                for gid in set(part.get("provider_references", [])) & SITES.keys():
                    require(r["negotiation_arrangement"] == "ffs", "Unexpected basis")
                    prices[gid, "MS-DRG-" + r["billing_code"][-3:]].extend(
                        part["negotiated_prices"]
                    )
    require(len(prices) == 4, "Expected two codes at each hospital")
    return {key: term(v) for key, v in prices.items()}


def verify(folder):
    require(hashfile(folder / "manifest.json") == PROOF, "Nebraska handoff drift")
    m = json.loads((folder / "manifest.json").read_bytes())
    ne = m["states"]["NE"]
    index = ROOT / "cache/discovery19/d881a2ea7a8859f8"
    raw = Path(ne["archive"])
    require(
        hashfile(index) == m["inputs"][str(index)]
        and hashfile(raw) == SHA
        and hashfile(folder / "opportunities.csv") == m["files"]["opportunities.csv"],
        "Input changed",
    )
    document = json.loads(index.read_bytes())
    require(
        document["reporting_entity_name"] == ENTITY
        and document["last_updated_on"] == "2027-01-01",
        "Index changed",
    )
    found = []
    for entry in document["reporting_structure"]:
        for plan in entry["reporting_plans"]:
            pid = plan["plan_id"]
            if pid not in PRODUCTS or plan["plan_name"] != "Nebraska-Provider-Network":
                continue
            require(
                plan["plan_market_type"] == "individual"
                and plan["plan_id_type"] == "HIOS"
                and plan["issuer_name"] == ENTITY
                and [v["location"] for v in entry["in_network_files"]]
                == [ne["product_routes"][pid]["url"]],
                "Index product mismatch",
            )
            found.append(pid)
    require(sorted(found) == sorted(PRODUCTS), "Missing or duplicate product")
    values = billing(raw)
    with (folder / "opportunities.csv").open(newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["basket_unit"] == "True"]
    require(
        len(rows) == len({(r["plan_id"], r["county"], r["code"]) for r in rows}) == 60,
        "Unexpected NE units",
    )
    for r in rows:
        gid = int(r["group_id"])
        npi, c, name = SITES[gid]
        require(
            r["npi"] == npi
            and r["county"] == c
            and r["business_name"] == name
            and r["tier"] == "NON-PREFERRED"
            and r["sha256"] == SHA
            and r["plan_id"][:10] in PRODUCTS
            and r["plan_id"] in ne["target_plans"]
            and int(r["cents"]) == values[gid, r["code"]],
            "Source mismatch",
        )
    return rows, m

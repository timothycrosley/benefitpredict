"""Join BCBSNM retail listings to the 2027 SBC products, excluding other years."""

import json
from collections import defaultdict

import ijson

if __package__:
    from .national import SITE, save
    from .national_rx import normalize
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_rx import normalize
    from national_sbc import fetch

BASE = "https://www.bcbsnm.com/aca-json/nm/"
DRUGS = BASE + "drugs_nm-1.json"
STORES = BASE + "pharmacy_provider_nm-1.json"


def matches(item, products):
    for row in item["plans"]:
        if (
            row["plan_id_type"] == "HIOS-PLAN-ID"
            and row["plan_id"] in products
            and 2027 in row["years"]
        ):
            yield row


def formulary(records, products):
    result = []
    for drug in records:
        groups = defaultdict(set)
        for p in matches(drug, products):
            name, tier, flags, code = normalize(drug, p)
            groups[tier, flags].add(p["plan_id"])
        if groups:
            if not code:
                raise ValueError("BCBSNM drug missing RxNorm")
            result.append(
                [
                    name,
                    code,
                    [
                        [tier, flags, sorted(ids)]
                        for (tier, flags), ids in sorted(groups.items())
                    ],
                ]
            )
    return sorted(result)


def directory(records, products):
    results = {}
    for store in records:
        if store["type"] != "FACILITY":
            continue
        for addr in store["addresses"]:
            if addr["state"] != "NM":
                continue
            tiers = {
                (p["plan_id"], p["network_tier"]) for p in matches(store, products)
            }
            if not tiers:
                continue
            # Apply one selected tier only when the whole comparison agrees.
            levels = {tier for _, tier in tiers}
            if (
                {pid for pid, _ in tiers} != products
                or len(levels) != 1
                or not levels <= {"PREFERRED", "NON-PREFERRED"}
            ):
                raise ValueError("Review plan-specific BCBSNM pharmacy tiers")
            street = " ".join(x for x in [addr["address"], addr.get("address1")] if x)
            label = ", ".join(
                (store["facility_name"], street, addr["city"], addr["zip"][:5])
            )
            preferred = "PREFERRED" in levels
            if results.setdefault(label, preferred) != preferred:
                results[label] = None
    return sorted(results.items())


def build_retail(cache, plans):
    products = {p["id"].split("-")[0] for p in plans}
    sources = json.loads(fetch(cache / "index", BASE + "index_nm.json").read_bytes())
    if (
        DRUGS not in sources["formulary_urls"]
        or STORES not in sources["provider_urls"]
        or len(products) != 8
    ):
        raise ValueError("Review BCBSNM directory URLs and products")
    drugs = formulary(json.loads(fetch(cache / "drugs", DRUGS).read_bytes()), products)
    with fetch(cache / "pharmacy_provider", STORES).open("rb") as f:
        stores = directory(ijson.items(f, "item"), products)
    # Store identical rule sets once. The group IDs retain exact plan matches.
    groups = {}
    rows = []
    for name, code, rules in drugs:
        key = json.dumps(rules)
        if key not in groups:
            groups[key] = len(groups)
        rows.append([name, code, groups[key]])
    covered = {pid for _, _, rules in drugs for _, _, ids in rules for pid in ids}
    if covered != products or len(stores) < 300 or len(rows) < 3500:
        raise ValueError("Incomplete BCBSNM retail data")
    save(
        SITE / "standards/NM2027-retail.json",
        {
            "stores": stores,
            "drugs": rows,
            "rules": [json.loads(k) for k in groups],
            "formulary": DRUGS,
            "directory": STORES,
        },
    )

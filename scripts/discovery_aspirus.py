"""Cross-check transcribed public Aspirus portal results against an immutable catalog."""

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from scripts.discovery_rates import require

PUBLIC = "https://aspirushealthplan.com/insurance/pricingtransparency"
PORTAL = "https://aspirus.healthsparq.com/healthsparq/public/#/one/&insurerCode=ASPIRUS_I&brandCode=ASPIRUS/machine-readable-transparency-in-coverage"
TOC = "2027-01-01_Aspirus-Health-Plan_index.json.gz"
# Shown under In Network Rates, transcribed December 25. Exclude ASO.
OBSERVED = {
    "86584WI001": [9012, 9013, 9023, 9025, 9026],
    "86584WI002": [9012, 9013, 9025, 9026],
    "86584WI003": [9000, 9002],
    "86584WI004": [9000, 9002],
    "19541MN001": [9041, 9042],
}
ACTIVE_PRODUCTS = {
    "86584WI001": (9, 20, "Signature"),
    "86584WI002": (3, 20, "Signature"),
    "19541MN001": (12, 5, "Aspirus Autograph Network"),
}


def bind(rows):
    out = {}
    seen = set()
    for state, plan, canonical, county, network, services in rows:
        product = plan[:10]
        require(
            product in ACTIVE_PRODUCTS
            and canonical == plan
            and len(plan) == 14
            and plan[-4:].isdigit()
            and product[5:7] == state,
            "Product scope",
        )
        require(
            (plan, county) not in seen
            and len(county) == 5
            and county.isdigit()
            and county.startswith({"WI": "55", "MN": "27"}[state]),
            "County collision",
        )
        seen.add((plan, county))
        require(network == ACTIVE_PRODUCTS[product][2], "Network changed")
        group = out.setdefault(
            plan, {"product": product, "network": network, "counties": [], "empty": []}
        )
        group["counties"].append(county)
        if services == 0:
            group["empty"].append(county)
    return out


def report(db):
    plans = bind(
        db.execute(
            """select state,plan,canonical_plan,county,name,current_services from current_basket where (state='WI' and issuer='86584') or (state='MN' and issuer='19541') order by plan,county"""
        )
    )
    require(
        Counter(p["product"] for p in plans.values())
        == {k: v[0] for k, v in ACTIVE_PRODUCTS.items()},
        "Unexpected catalog",
    )
    for p in plans.values():
        require(
            len(p["counties"]) == ACTIVE_PRODUCTS[p["product"]][1], "Geography changed"
        )
    require(
        len({tuple(p["counties"]) for p in plans.values()}) == 2, "County sets changed"
    )
    return {
        "checked": "2026-12-25",
        "issuer_page": PUBLIC,
        "portal": PORTAL,
        "index_name": TOC,
        "displayed_count": 59,
        "displayed_date": "2027-01-01",
        "routes": {
            k: [f"2027-01-01_{n}_ASPR_OptumInsight.json.gz" for n in numbers]
            for k, numbers in OBSERVED.items()
        },
        "plans": plans,
        "credit": 0,
        "status": "Future-dated product metadata only. Filenames transcribed from public UI. No receipt for rate or TOC bytes. No direct HIOS plan, tier, provider, participation or pricing assertion.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    path = parser.parse_args().inventory.resolve(strict=True)
    with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        print(json.dumps(report(db), sort_keys=True, indent=2))

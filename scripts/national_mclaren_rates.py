"""Michigan McLaren individual HMO and Silver Rewards professional rates."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import records, resolve_billing_names
from national_rates import CODES
from national_sparq_rates import fetch, publication

from benefitpredict.warehouse import run_rust_ingest

BASE = "https://www.mclarenhealthplan.org/Uploads/Public/Documents/HealthPlan/documents/no-surprise-bill-mhp-mrf/McLarenHealthPlan_Community_Individual_in-network-rates"
INDEX = BASE + "_table_of_content.json"
SOURCE = BASE + ".json"
NETWORK = "McLaren Health Plan Community"
ENTITY = "McLarenHealthPlan"
DESIGNS = {
    "MHP Young Adult/Catastrophic": "Catastrophic",
    "MHP Silver Exchange": "Silver",
    "MHP Gold": "Gold",
    "MHP Bronze": "Bronze",
    "MHP Bronze Saver (Expanded)": "Bronze HSA",
    "MHP Silver Exchange Rewards": "Silver Exchange Rewards",
    "MHP Gold Standard": "Gold Standard",
    "MHP Silver Standard": "Silver Standard",
    "MHP Expanded Bronze Standard": "Bronze Expanded Standard",
}


def schedules(index, month, plans):
    day = index["last_updated_on"]
    publication(day, month)
    if (
        index["reporting_entity_name"] != ENTITY
        or index["reporting_entity_type"] != "Commercial Indvl"
    ):
        raise ValueError("Review McLaren issuer")
    names = set()
    for row in index["reporting_structure"]:
        for plan in row["reporting_plans"]:
            if (
                plan["plan_id_type"] != "hios"
                or plan["plan_id"] != "74917"
                or plan["issuer_name"] != ENTITY
                or plan["plan_market_type"] != "individual"
            ):
                continue
            if {f["location"] for f in row["in_network_files"]} != {SOURCE}:
                raise ValueError("Review McLaren individual schedule")
            names.add(plan["plan_name"].partition(" HMO ")[2].split(" - ")[0])
    result = {"Commercial Contracted": set(), "Commercial Rewards": set()}
    for p in plans:
        if (
            p["id"][:10] != "74917MI002"
            or p["issuer"] != NETWORK
            or p["network"] != NETWORK
            or p["type"] != "HMO"
            or DESIGNS.get(p["name"]) not in names
        ):
            continue
        rewards = p["name"] == "MHP Silver Exchange Rewards"
        result["Commercial Rewards" if rewards else "Commercial Contracted"].add(
            p["id"]
        )
    if not all(result.values()):
        raise ValueError("Missing McLaren designs")
    return day, result


def mclaren_rates(cache, download, site, month):
    root = cache / "mclaren"
    root.mkdir(exist_ok=True, parents=True)
    catalog = (
        p
        for path in (site / "data/MI").glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
    )
    day, networks = schedules(
        json.loads(fetch(root, INDEX, download, True).read_bytes()), month, catalog
    )
    source = fetch(root, SOURCE, download, True)
    for header, ids in networks.items():
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            stats = run_rust_ingest(
                source,
                folder,
                codes=list(CODES),
                expected_network=header,
                filter_network=True,
                outpatient_only=True,
            )
            if (
                stats["reporting_entity_name"] != ENTITY
                or stats["last_updated_on"] != day
                or not stats["provider_rows"]
            ):
                raise ValueError("Check McLaren rate publication")
            resolve_billing_names(folder, cache)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                "MI",
                ids,
                site,
                required_network=NETWORK,
                unique_only=True,
                fee_fallback=True,
                urgent=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="MCLMI" + header.split()[-1].upper(),
                    date=day,
                    carrier="McLaren · " + header,
                    issuerNetwork=True,
                    networkName=header,
                    index=INDEX,
                    source=SOURCE,
                )
                yield county, summary, groups
                count += 1
            if not count:
                raise ValueError("Check McLaren network " + header)
            print(header, count, "counties", flush=True)

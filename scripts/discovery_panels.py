"""2027 HIOS panel audit for Oklahoma CommunityCare and University of Utah."""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_fhcp import RAW, REGISTRY_SHA
from scripts.discovery_ky import digest, require
from scripts.discovery_mmo import records

PANELS = {
    "OK": {
        "OKN001": ("OKS001", "98905OK013", "Select Plus", 10, 27),
        "OKN002": ("OKS002", "98905OK034", "Ascension St. John Empower", 7, 5),
        "OKN003": ("OKS003", "98905OK033", "Saint Francis Network", 2, 6),
        "OKN004": ("OKS004", "98905OK035", "CommunityCare DPC", 6, 9),
    },
    "UT": {
        "UTN001": ("UTS002", "42261UT006", "PREMIER", 6, 25),
        "UTN002": ("UTS001", "42261UT006", "U-HEALTH-PLUS", 6, 2),
    },
}
UT_DOC = "https://doc.uhealthplan.utah.edu/"
UT_JSON = UT_DOC + "individual/json/"
UT_TIC = UT_DOC + "machine-readable-data/TIC_MRF/u-of-u-health-plans_index.json"
OK_JSON = "https://secure.ccok.com/json/"
SOURCES = {
    "OK": {
        "index": (
            "mr98905OK-628728f5b3ff64ae",
            OK_JSON + "index.json",
            "512f2379b947196aef75a18647f4680472c7fc46a6f45a89aa9bcaee624e3702",
        ),
        "plans": (
            "plan-c21da6c3d3a216c8",
            OK_JSON + "plans.json",
            "e6cd22389495936fa84040e11cc399d426642e41962e156b289af2b008265631",
        ),
        "providers": (
            "f1e08befab19431e7e27.json",
            OK_JSON + "providers.json",
            "25fe847510dac8e566e1a652fcec6ac1c9bfedbb800d55d26855eb8f7de9ed28",
        ),
        "page": (
            "products.html",
            "https://www.ccok.com/plans-and-coverage/Individual-and-Family/index.asp?planyear=2027",
            "a4ad1865c9fb3acff055596eb55f42828c47b5faef32418b9456443b5147383d",
        ),
    },
    "UT": {
        "index": (
            "mr42261UT-ade9eab2060df1dc",
            UT_JSON + "42261_UT_index.json",
            "5df60f3a4c61299bf1d0f966e06879a02cf8bd2b537b610924745c23611b5cf5",
        ),
        "plans": (
            "plan-0a1c30b70f93472d",
            UT_JSON + "42261_UT_Plans_2027.json",
            "fadefe8bdc7b75d8289bd77ac36a09e96269bbc9e50223b23b79a8f43aaac9b0",
        ),
        "providers": (
            "31dcedfb0e92173fb7b5.json",
            UT_JSON + "42261_UT_provider.json",
            "59ae26377e61d4b3299e418fa7281f4dd0cbcb4c6c1155deb6501e41103d505e",
        ),
        "page": (
            "page.html",
            "https://uhealthplan.utah.edu/interoperability/machine-readable-data",
            "db26453ff14499794e56044c373b01f1f9db4c743a88c78aa44e5562be829232",
        ),
        "tic": (
            "tic.json",
            UT_TIC,
            "4dcee3fd17e05ec464d268d10704d8225ca72b4051995a53452fcc70636c176e",
        ),
    },
}
PUFS = {k: v for k, v in RAW.items() if k.endswith(".zip")}


def federal(raw, state):
    issuer = {"OK": "98905", "UT": "42261"}[state]

    def rows(key):
        for row in records(raw / (key + "-puf.zip")):
            if (
                row["BusinessYear"],
                row["StateCode"],
                row["IssuerId"],
                row["MarketCoverage"],
                row["DentalOnlyPlan"],
            ) == ("2027", state, issuer, "Individual", "No"):
                yield row

    panels = {}
    areas = defaultdict(set)
    for row in rows("service-area"):
        require(row["PartialCounty"] == "No" and not row["ZipCodes"], "Partial county")
        areas[row["ServiceAreaId"]].add(row["County"])
    for row in rows("network"):
        panel = row["NetworkId"]
        area, prod, label, _, size = PANELS[state][panel]
        require(
            len(areas[area]) == size and panel not in panels, "County or network drift"
        )
        panels[panel] = {
            "name": row["NetworkName"],
            "url": row["NetworkURL"],
            "product": prod,
            "directory_name": label,
            "area": area,
            "fips": sorted(areas[area]),
            "plans": {},
        }
    variants = set()
    for row in rows("plan-attributes"):
        pid = row["StandardComponentId"]
        vid = row["PlanId"]
        variants.add(vid.replace("-", ""))
        if not vid.endswith("-01"):
            continue
        panel = panels[row["NetworkId"]]
        require(
            vid == pid + "-01"
            and pid.startswith(panel["product"])
            and panel["area"] == row["ServiceAreaId"]
            and pid not in panel["plans"]
            and row["PlanType"] == {"OK": "HMO", "UT": "EPO"}[state],
            "Conflicting base plan",
        )
        panel["plans"][pid] = {
            "name": row["PlanMarketingName"],
            "sbc": row["URLForSummaryofBenefitsCoverage"],
        }
    require(
        panels.keys() == PANELS[state].keys()
        and all(len(v["plans"]) == PANELS[state][k][3] for k, v in panels.items()),
        "Plan count",
    )
    return panels, variants


def ok_grid(panels, page):
    items = re.findall(
        'data-network="([^"]+)"[^>]*><div [^>]*data-hios="([^"]+)"[^>]*><span [^>]*data-plan="2027([^"]+)" data-planyear="2027"[^>]*data-pname="([^"]+)"',
        page,
    )
    grid = {}
    for network, key, confirmed, name in items:
        require(
            key == confirmed and key.endswith("-00") and key[:14] not in grid,
            "Duplicate plan card",
        )
        grid[key[:14]] = network, " ".join(name.split())
    for panel in panels.values():
        for pid, plan in panel["plans"].items():
            network, name = grid.pop(pid)
            require(network == panel["directory_name"], "Conflicting plan network")
            if name != plan["name"]:
                require(
                    pid == "98905OK0340005"
                    and name == plan["name"].replace("Ascenson", "Ascension"),
                    "Title change",
                )
                plan["issuer_spelling"] = name
    return sorted(grid)


def ut_tic(panels, variants, groups):
    owners = {pid: k for k, v in panels.items() for pid in v["plans"]}
    matches = {}
    for group in groups:
        for p in group["reporting_plans"]:
            vid = p["plan_id"]
            if p["plan_id_type"] != "HIOS" or vid[:14] not in owners:
                continue
            require(
                vid in variants and vid not in matches,
                "Unexpected or duplicated HIOS variant",
            )
            (location,) = group["in_network_files"]
            market = p["plan_market_type"]
            require(
                market == ("individual" if vid.endswith("00") else "group"),
                "Review changed market label",
            )
            matches[vid] = market
            panel = panels[owners[vid[:14]]]
            require(
                panel.setdefault("tic_url", location["location"])
                == location["location"],
                "Multiple files per panel",
            )
    require(
        set(matches) == variants
        and len({p["tic_url"] for p in panels.values()}) == len(panels),
        "Incomplete file assignment",
    )
    return Counter(matches.values())


def membership(plans, by_network, tier):
    ids = {
        p["plan_id"]
        for p in plans
        if 2027 in p["years"]
        and p["plan_id_type"] == "HIOS-PLAN-ID"
        and p["network_tier"] == tier
    }
    for network, expected in by_network.items():
        if ids & expected:
            require(expected <= ids, "Incomplete panel")
            yield network


def directory(source, panels, state):
    by_network = {k: set(v["plans"]) for k, v in panels.items()}
    sites = set()
    stats = Counter()
    dates = Counter()
    with source.open("rb") as f:
        for row in ijson.items(f, "item"):
            dates[row["last_updated_on"]] += 1
            network_ids = list(
                membership(
                    row["plans"],
                    by_network,
                    "PREFFERED" if state == "OK" else "PREFERRED",
                )
            )
            stats[row["type"]] += 1
            if not re.fullmatch("1[0-9]{9}", str(row["npi"])):
                continue
            for a in row.get("addresses") or []:
                postal = str(a["zip"])[:5]
                if (
                    a["state"] != state
                    or not a.get("city")
                    or not a.get("address")
                    or not re.fullmatch("[0-9]{5}", postal)
                ):
                    continue
                for network in network_ids:
                    sites.add(
                        (
                            network,
                            row["npi"],
                            row["type"],
                            a["city"].strip().upper(),
                            postal,
                        )
                    )
    require(
        min(dates) >= "2026-12-01" and max(dates) <= "2026-12-25",
        "Changed directory dates",
    )
    return sites, stats, dates


def link(db, registry, sites, panels, state):
    db.read_parquet(str(registry)).create_view("registry")
    db.execute(
        "create temp table sites as select unnest(?) network,unnest(?) npi,unnest(?) entity,unnest(?) city,unnest(?) postal",
        list(zip(*sites)),
    )
    db.execute("create temp table areas(network varchar,county varchar)")
    db.executemany(
        "insert into areas values(?,?)",
        [(k, c) for k, p in panels.items() for c in p["fips"]],
    )
    db.execute(
        """create temp table local as select distinct network,npi,entity,county,s.city,postal,tax
        from registry r join sites s using(npi,postal) join areas using(network,county)
        where r.state=? and s.city=upper(trim(r.city))
        and ((r.kind='1' and entity='INDIVIDUAL') or (r.kind='2' and entity='FACILITY'))""",
        [state],
    )
    for k, p in panels.items():
        p["local_by_county"] = {
            c: {"clinicians": i, "facilities": f}
            for c, i, f in db.execute(
                """select county,count(distinct npi) filter(where entity='INDIVIDUAL'),count(distinct npi) filter(where entity='FACILITY') from local where network=? group by county""",
                [k],
            ).fetchall()
        }
        p["local_npis"] = dict(
            db.execute(
                "select entity,count(distinct npi) from local where network=? group by entity",
                [k],
            ).fetchall()
        )


def review(root, cache, folder, state, private=False):
    require(not private or state == "OK", "No other private extracts")
    raw = root / "raw/parity20"
    paths = {}
    for key, (filename, _, sha) in SOURCES[state].items():
        path = (
            cache
            if key == "providers"
            else raw
            if key in ("plans", "index")
            else folder
        ) / filename
        require(digest(path) == sha, "Changed " + key)
        paths[key] = path
    for key, (_, sha) in PUFS.items():
        require(digest(raw / key) == sha, "Changed " + key)
    panels, variants = federal(raw, state)
    index = json.loads(paths["index"].read_bytes())
    require(
        SOURCES[state]["plans"][1] in index["plan_urls"]
        and SOURCES[state]["providers"][1] in index["provider_urls"],
        "Different index",
    )
    plans = defaultdict(list)
    for plan in json.loads(paths["plans"].read_bytes()):
        if 2027 in plan["years"] and plan["plan_id_type"] == "HIOS-PLAN-ID":
            plans[plan["plan_id"]].append(plan)
    for panel in panels.values():
        for pid, market in panel["plans"].items():
            tier = "PREFFERED" if state == "OK" else panel["directory_name"]
            require(
                plans[pid]
                and all(p["network"] == [{"network_tier": tier}] for p in plans[pid]),
                "Conflict in tier",
            )
            if state == "UT":
                (p,) = plans[pid]
                require(
                    p["marketing_name"] == market["name"]
                    and p["summary_url"] == market["sbc"],
                    "Different title or SBC",
                )
    page = paths["page"].read_text()
    extra = {}
    if state == "OK":
        extra["outside_01"] = ok_grid(panels, page)
        require(
            set(extra["outside_01"])
            == set(plans) - {pid for v in panels.values() for pid in v["plans"]},
            "Extra IDs",
        )
    else:
        require(UT_TIC in page, "Updated disclosures")
        extra["tic_market_labels"] = ut_tic(
            panels,
            variants,
            json.loads(paths["tic"].read_bytes())["reporting_structure"],
        )
    sites, stats, dates = directory(paths["providers"], panels, state)
    registry = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(registry) == REGISTRY_SHA, "Changed registry")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "130MB",
            "temp_directory": "",
            "preserve_insertion_order": "false",
        }
    ) as db:
        link(db, registry, sites, panels, state)
        if state == "OK":
            from scripts.discovery_ok import leads

            extra["tic_leads"] = leads(db, root, folder)
            if private:
                from scripts.discovery_ok import private_rows

                private_rows(db, folder, panels, dates)
    return {
        "state": state,
        "year": 2027,
        "panels": panels,
        "sources": SOURCES[state],
        "federal": PUFS,
        "registry": REGISTRY_SHA,
        "raw_provider_rows": stats,
        "directory_dates": dates,
        "new_prices": 0,
        **extra,
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("state", choices=PANELS)
    args.add_argument("--private", action="store_true")
    for name in ("root", "cache", "folder"):
        args.add_argument(name, type=Path)
    print(json.dumps(review(**vars(args.parse_args())), sort_keys=True, indent=2))

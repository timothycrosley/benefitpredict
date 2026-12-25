"""Audit 2027 FHCP directory scope without assigning individual prices."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES
from scripts.discovery_ky import digest, require
from scripts.discovery_mmo import CMS, records

PAGE = "https://www.fhcp.com/for-providers/compliance/"
XML = "https://www.fhcp.com/documents/files/compliance/json/FHCP_INNETWORKRATEFILE.xml"
PLANS = "https://fm.formularynavigator.com/jsonFiles/publish/126/71/plans.json"
PROVIDERS = "https://www.fhcp.com/xml/Providers.json"
RAW = {
    "plan-f994114b73e94edb": (
        PLANS,
        "fd2173d3c22bd93877243a617846d129b22b00090f983d326aca9695a12ca8e5",
    ),
    "mr56503FL-cf5e9f34a2f26821": (
        "https://www.fhcp.com/xml/cms-data-index.json",
        "2245e17828834a536346d63a30fab03b73554b22ab50b364756903dac374977b",
    ),
    "network-puf.zip": (
        CMS + "network-puf.zip",
        "974acf182f959439f335d747ebcf5c4ca1530c332eab44a932b619b1aeba20fc",
    ),
    "plan-attributes-puf.zip": (
        CMS + "plan-attributes-puf.zip",
        "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
    ),
    "service-area-puf.zip": (
        CMS + "service-area-puf.zip",
        "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
    ),
}
PROVIDER_SHA = "fcf98b5397ba6f2776c55398df716e6d5cc98b0a97fb7fdad02d7cb70c58ecb2"
REGISTRY_SHA = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"


def federal(path):
    for row in records(path):
        if (
            row["BusinessYear"],
            row["StateCode"],
            row["IssuerId"],
            row["MarketCoverage"],
            row["DentalOnlyPlan"],
        ) == ("2027", "FL", "56503", "Individual", "No"):
            yield row


def preferred(rows):
    return {
        p["plan_id"]
        for p in rows
        if p["plan_id_type"] == "HIOS-PLAN-ID"
        and p["network_tier"] == "PREFERRED"
        and 2027 in p["years"]
    }


def locations(row):
    if not "2025-12-25" <= row["last_updated_on"] <= "2026-12-25" or not re.fullmatch(
        r"1[0-9]{9}", row["npi"]
    ):
        return
    for a in row.get("addresses") or []:
        if (
            a["state"] == "FL"
            and a.get("address")
            and a.get("city")
            and re.fullmatch("[0-9]{5}", str(a["zip"])[:5])
        ):
            yield (
                row["npi"],
                row["type"],
                a["city"].strip().upper(),
                str(a["zip"])[:5],
                row.get("accepting") == "accepting",
            )


def counts(registry, sites, areas):
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "120MB", "temp_directory": ""}
    ) as db:
        db.execute(
            "create temp table observations(npi varchar,kind varchar,city varchar,postal varchar,accepting boolean)"
        )
        db.executemany("insert into observations values(?,?,?,?,?)", list(sites))
        db.read_parquet(str(registry)).create_view("registry")
        db.execute(
            """create temp table linked as select distinct county,o.kind,npi,accepting,tax from registry r join observations o using(npi,postal)
            where r.state='FL' and upper(trim(r.city))=o.city and r.county in (from unnest(?))
            and ((r.kind='1' and o.kind='INDIVIDUAL') or (r.kind='2' and o.kind='FACILITY'))""",
            [sorted(areas)],
        )
        db.execute("create temp table prefixes(prefix varchar)")
        db.executemany(
            "insert into prefixes values(?)", [(p,) for p in ROLES["primary"]]
        )
        matched = db.execute("""with primary_role as (select distinct npi from (select npi,unnest(string_split(tax,' ')) s from linked where kind='INDIVIDUAL')
           join prefixes on starts_with(s,prefix))
           select county,count(distinct npi) filter(where kind='FACILITY'),
             count(distinct npi) filter(where kind='INDIVIDUAL'),count(distinct primary_role.npi),
             count(distinct primary_role.npi) filter(where accepting)
           from linked left join primary_role using(npi) group by county""").fetchall()
    return {
        county: {
            "facilities": f,
            "clinicians": n,
            "primary_taxonomy": p,
            "accepting_primary_taxonomy": a,
        }
        for county, f, n, p, a in matched
    }


def review(root, directory):
    raw = root / "raw/parity20"
    for filename, (_, sha) in RAW.items():
        require(digest(raw / filename) == sha, "Changed " + filename)
    index = json.loads((raw / "mr56503FL-cf5e9f34a2f26821").read_bytes())
    require(
        index["provider_urls"] == [PROVIDERS]
        and index["plan_urls"] == [PLANS]
        and digest(directory) == PROVIDER_SHA,
        "Changed issuer data",
    )
    (net,) = federal(raw / "network-puf.zip")
    require(
        (net["NetworkId"], net["NetworkName"])
        == ("FLN001", "FHCP HMO Individual Network"),
        "Changed network",
    )
    areas = set()
    for row in federal(raw / "service-area-puf.zip"):
        require(
            row["ServiceAreaId"] == "FLS001"
            and row["PartialCounty"] == "No"
            and not row["ZipCodes"],
            "Changed geography",
        )
        areas.add(row["County"])
    marketplace = {}
    for row in federal(raw / "plan-attributes-puf.zip"):
        if row["PlanId"].endswith("-01"):
            require(
                row["NetworkId"] == "FLN001" and row["ServiceAreaId"] == "FLS001",
                "Different network",
            )
            marketplace[row["StandardComponentId"]] = row[
                "URLForSummaryofBenefitsCoverage"
            ]
    plans = {
        r["plan_id"]: r["marketing_name"]
        for r in json.loads((raw / "plan-f994114b73e94edb").read_bytes())
        if 2027 in r["years"]
        and r["plan_id_type"] == "HIOS-PLAN-ID"
        and r["network"] == [{"network_tier": "PREFERRED"}]
        and r["plan_id"].startswith("56503FL")
    }
    individual = {pid for pid, name in plans.items() if " IND " in name}
    small = {pid for pid, name in plans.items() if " SMAG " in name}
    require(
        set(marketplace) <= individual
        and (len(marketplace), len(areas), len(individual), len(small))
        == (25, 5, 32, 60),
        "Changed plan roster",
    )
    sites = set()
    rows = Counter()
    common = set(plans)
    any_match = set()
    with directory.open("rb") as f:
        for r in ijson.items(f, "item"):
            matched = preferred(r["plans"])
            common &= matched
            any_match |= matched
            rows[r["type"]] += 1
            require(individual <= matched, "Do not generalize incomplete roster")
            sites.update(locations(r))
    registry = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(registry) == REGISTRY_SHA, "Changed registry")
    local = counts(registry, sites, areas)
    require(local.keys() == areas, "Missing counties")
    return {
        "year": 2027,
        "issuer": "56503",
        "directory": net["NetworkURL"],
        "network": "FLN001",
        "service_area": "FLS001",
        "marketplace_sbc": marketplace,
        "individual_outside_variant_01": sorted(individual - set(marketplace)),
        "small_group_shared": sorted(small & common),
        "small_group_unlinked": sorted(small - any_match),
        "raw_rows": rows,
        "eligible_by_county": local,
        "sources": RAW,
        "providers": [PROVIDERS, PROVIDER_SHA],
        "registry": REGISTRY_SHA,
        "notice": PAGE,
        "xml": XML,
        "price_links": 0,
        "status": "hold_xml_unavailable",
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("root", type=Path)
    args.add_argument("directory", type=Path)
    print(json.dumps(review(**vars(args.parse_args())), sort_keys=True, indent=2))

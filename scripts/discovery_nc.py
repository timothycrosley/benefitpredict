"""Audit the Blue Care and Blue Local Atrium network gaps. Read-only, offline."""

import argparse
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

import duckdb

from scripts.discovery_ky import digest, require
from scripts.discovery_mmo import CMS, records

ORIGIN = "https://mrfmftprod.bcbsnc.com/prod/etl/outbound/"
INDEX = (
    ORIGIN
    + "table-of-contents/non-aso/2026-11-24_blue-cross-and-blue-shield-of-north-carolina_index.json"
)
ATRIUM = "https://mrfmftprod.bcbsnc.com/prod/etl/outbound/in-network-rates/2026-11-17_Blue-Local-Atrium-Group_B00000000012_in-network-rates.json.gz"
ISSUER = "blue cross and blue shield of north carolina"
NETWORK = {
    "NCN015": ("11512NC041", "EPO Blue Local Atrium", "9"),
    "NCN016": ("11512NC043", "HMO Blue Care", "6"),
}
INPUTS = {
    "network-puf.zip": "974acf182f959439f335d747ebcf5c4ca1530c332eab44a932b619b1aeba20fc",
    "plan-attributes-puf.zip": "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
    "service-area-puf.zip": "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
    "11512NC-c698978ab7b5765f": "c52c4dd7eda036f2247182fe9a165e9ef912c0d99839272573236975863069ad",
}
PAGE = {
    "page.html": (
        "https://www.bcbsnc.com/policies-best-practices/machine-readable-files",
        "5b404e2511747505efe261b45bcf573420059a585f3472a43f2d2890882fa6f2",
    ),
    "atrium.html": (
        "https://www.bcbsnc.com/shop-plans/health/blue-local-atrium-plan",
        "5cde930d13699e3b8b81e5b1268f1fbc60e3f97b0ef21a9411ee42c48e277449",
    ),
    "bluecare.html": (
        "https://www.bcbsnc.com/shop-plans/health/blue-care-plan",
        "571cacc369e91571c8a9ec12c70b9c5148b4af4b4093bbae34aa2b0eb3be9c42",
    ),
    "atrium.gz": (
        ATRIUM,
        "a360d810b0bbe8260798e536101a3e9461c080a106ccd201d4b2c56770583926",
    ),
}
SNAPSHOT = "dde1029dd9fdfdae469f9e90a9abce4257f69f7edd69a2b7365036e1bbeb5967"


def index_links(data):
    require(data["reporting_entity_name"].lower() == ISSUER, "Wrong insurer")
    out = defaultdict(set)
    for row in data["reporting_structure"]:
        for plan in row["reporting_plans"]:
            pid = plan["plan_id"]
            if not re.fullmatch(r"11512NC04[13]\d{4}", pid):
                continue
            if (
                plan["plan_id_type"].lower() != "hios"
                or plan["plan_market_type"] != "individual"
                or plan["issuer_name"].lower() != ISSUER
            ):
                continue
            files = row.get("in_network_files") or []
            out[pid].update(f["location"] for f in files)
    return {k: sorted(v) for k, v in out.items()}


def state_rows(path):
    for r in records(path):
        if (
            r["BusinessYear"],
            r["StateCode"],
            r["IssuerId"],
            r["MarketCoverage"],
            r["DentalOnlyPlan"],
        ) == ("2027", "NC", "11512", "Individual", "No"):
            yield r


def plan_keys(folder):
    networks = {r["NetworkId"]: r for r in state_rows(folder / "network-puf.zip")}
    areas = defaultdict(set)
    for row in state_rows(folder / "service-area-puf.zip"):
        key = row["ServiceAreaId"]
        require(
            row["CoverEntireState"] == "No"
            and row["PartialCounty"] == "No"
            and not row["ZipCodes"]
            and row["County"] not in areas[key],
            "Service area changed",
        )
        areas[key].add(row["County"])
    plans = {}
    for row in state_rows(folder / "plan-attributes-puf.zip"):
        network = row["NetworkId"]
        if network not in NETWORK or not row["PlanId"].endswith("-01"):
            continue
        pid = row["StandardComponentId"]
        prefix, name, identifier = NETWORK[network]
        url = networks[network]["NetworkURL"]
        require(
            pid.startswith(prefix)
            and pid not in plans
            and row["PlanId"] == pid + "-01"
            and row["PlanEffectiveDate"] == "2027-01-01"
            and row["PlanExpirationDate"] == "2027-12-31"
            and networks[network]["NetworkName"] == name
            and url
            == "https://healthnav.bcbsnc.com/?ci=COMMERCIAL&network_id=" + identifier,
            "Plan scope mismatch",
        )
        area = row["ServiceAreaId"]
        require(areas[area], "No counties")
        plans[pid] = {
            "plan_name": row["PlanMarketingName"],
            "network": network,
            "network_name": name,
            "directory": url,
            "area": area,
            "counties": sorted(areas[area]),
            "filing_status": row["IsNewPlan"],
            "sbc_link": row["URLForSummaryofBenefitsCoverage"],
            "brochure_link": row["PlanBrochure"],
        }
    return plans


def classify(pid, record, links):
    """Separate missing rows, empty link arrays and failed files."""
    if pid not in links:
        return "missing_hios_id"
    if not links[pid]:
        return "no_in_network_files"
    if links[pid] == [ATRIUM] and record["network"] == "NCN015":
        return "empty_atrium_gzip"
    return "review_new_file"


def report(root, work, new_index=None):
    folder = root / "raw/parity20"
    for name, sha in INPUTS.items():
        require(digest(folder / name) == sha, "Changed " + name)
    for name, (_, sha) in PAGE.items():
        require(digest(work / name) == sha, "Changed " + name)
    require(
        INDEX in (work / "page.html").read_text()
        and gzip.decompress((work / "atrium.gz").read_bytes()) == b"",
        "Disclosure changed",
    )
    plans = plan_keys(folder)
    baseline = index_links(
        json.loads((folder / "11512NC-c698978ab7b5765f").read_bytes())
    )
    snapshot = root / "staging/broad-20261223/release/NC/plans.parquet"
    require(digest(snapshot) == SNAPSHOT, "Changed candidate")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "85MB", "temp_directory": ""}
    ) as db:
        rows = db.execute(
            """select plan_id,county,county_name,network_name from read_parquet(?)
            where year=2027 and left(plan_id,10) in ('11512NC041','11512NC043')""",
            [str(snapshot)],
        ).fetchall()
    require(
        len(rows) == 1018
        and {(pid, c, net) for pid, c, _, net in rows}
        == {
            (pid, c, r["network_name"])
            for pid, r in plans.items()
            for c in r["counties"]
        },
        "Catalog mismatch",
    )
    listed = (
        (work / "atrium.html")
        .read_text()
        .split("available in these NC counties:</p>", 1)[1]
        .split("</ul>", 1)[0]
    )
    counties = {
        loc.removesuffix(" County")
        for pid, _, loc, net in rows
        if net == "EPO Blue Local Atrium"
    }
    require(
        counties == set(re.findall(r"<li>([^<]+)</li>", listed)),
        "Atrium county conflict",
    )
    result = defaultdict(list)
    for pid, r in plans.items():
        status = classify(pid, r, baseline)
        require(
            (status == "missing_hios_id") == (r["filing_status"] == "New"),
            "Check new plan year",
        )
        r["status"] = status
        result[status].append(pid)
    require(
        {k: len(v) for k, v in result.items()}
        == {"missing_hios_id": 43, "no_in_network_files": 9, "empty_atrium_gzip": 36},
        "Review source drift",
    )
    output = {
        "year": 2027,
        "issuer": "11512",
        "network_source": CMS + "network-puf.zip",
        "attributes_source": CMS + "plan-attributes-puf.zip",
        "area_source": CMS + "service-area-puf.zip",
        "index": INDEX,
        "input_sha256": INPUTS,
        "pages": PAGE,
        "plans": plans,
        "new_price_links": 0,
        "retained_catalog_sha256": SNAPSHOT,
    }
    if new_index:
        data = json.loads(new_index.read_bytes())
        require(data["last_updated_on"] > "2026-11-24", "Stale refresh")
        fresh = index_links(data)
        output["new_review"] = {
            "sha256": digest(new_index),
            "date": data["last_updated_on"],
            "changed": {
                p: fresh.get(p) for p in plans if fresh.get(p) != baseline.get(p)
            },
        }
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--new-index", type=Path)
    print(json.dumps(report(**vars(parser.parse_args())), sort_keys=True, indent=2))

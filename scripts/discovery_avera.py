"""Verify South Dakota Avera sponsor, geography and mixed billing scope. Offline only."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path
from zipfile import ZipFile

import ijson

from scripts.discovery_rates import digest, require
from scripts.discovery_wellmark import PUF

ROOT = Path("/mnt/benefitpredict")
RAW = ROOT / "raw/parity20"
BASE = "https://portaldocs.avera.org/machinereadablefiles/"
INDEX = "3ce5406995ff83b9bed6997d6ca71631f8ead14af7287e8bb13c9ba181057e72"
ROSTER = "00945ccbb836ca825237781925c8ffab301185cb7c527520436b6afab8712447"
DIRECTORY = "4fa1cd6c2039fc23560dc7c310a3f186b2e357e2e92def4d37b616071537c5d2"
LINK = "https://www.ahsecure.net/CMS/plans-1.json"
TOC = BASE + "InNetwork/2026-12-01_Avera-Health-Plans_index.json"
SPECS = {
    "DirectConnect": (
        "60536SD006",
        "SDN002",
        "HMO",
        {"SDS002"},
        4,
        "495df46bcc961e181dfc10fed63e403db670e32d70cfea1258ff5c843cc5d497",
        "2026-12-31",
        38119,
    ),
    "ConnectPlus": (
        "60536SD008",
        "SDN001",
        "EPO",
        {"SDS001", "SDS003"},
        0,
        "582cc67cdfb989846f95bdcf084bee2fd88a34ba5fb50ef5b5ed3a195ba28933",
        "2027-04-30",
        53652,
    ),
}


def puf(table):
    p = RAW / (table + "-puf.zip")
    require(digest(p) == PUF[table], "PUF drift")
    with ZipFile(p) as z, z.open(table + "-puf.csv") as f:
        for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            if (
                row["IssuerId"] == "60536"
                and row["MarketCoverage"] == "Individual"
                and row["DentalOnlyPlan"] == "No"
            ):
                require(
                    row["BusinessYear"] == "2027" and row["StateCode"] == "SD",
                    "Market drift",
                )
                yield row


def open_file(sha):
    return zstd.open(ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst"), "rb")


def pinned(sha):
    with open_file(sha) as f:
        require(
            hashlib.file_digest(f, "sha256").hexdigest() == sha, "Disclosure checksum"
        )
    with open_file(sha) as f:
        header = f.read(250).decode()
        require(
            '"last_updated_on": "2026-12-01"' in header
            and '"reporting_entity_name": "Avera Health Plans, Inc."' in header,
            "Metadata drift",
        )


def scope(price, expiry):
    require(
        price["billing_class"] == "both"
        and price["setting"] == "both"
        and price["expiration_date"] == expiry,
        "Check new applicable terms",
    )
    pos = price["service_code"]
    require(pos == ["CSTM-00"] or len(pos) > 1, "New single POS")
    return ",".join(pos)


def inspect(family):
    *_, sha, expiry, total = SPECS[family]
    pinned(sha)
    with open_file(sha) as f:
        refs = {
            g["provider_group_id"]: g["network_name"]
            for g in ijson.items(f, "provider_references.item")
            if family in g["network_name"]
        }
    amounts = Counter()
    basis = Counter()
    with open_file(sha) as f:
        for item in ijson.items(f, "in_network.item"):
            code = item["billing_code_type"]
            if code not in ("CPT", "HCPCS", "MS-DRG"):
                continue
            for group in item["negotiated_rates"]:
                if not refs.keys() & set(group["provider_references"]):
                    continue
                for p in group["negotiated_prices"]:
                    basis[code + " " + p["negotiated_type"]] += 1
                    if p["negotiated_type"] == "negotiated":
                        require(
                            item["negotiation_arrangement"] == "ffs",
                            "Unexpected reimbursement",
                        )
                        amounts[scope(p, expiry)] += 1
    require(
        amounts.total() == total and basis["MS-DRG percentage"] == 768,
        "Changed raw terms",
    )
    return {
        "sha256": sha,
        "network_groups": len(refs),
        "single_label_groups": sum(x == [family] for x in refs.values()),
        "basis": basis,
        "negotiated_pos": amounts,
        "billing_class": "both",
        "setting": "both",
        "expiry": expiry,
    }


def sponsors(group, family):
    results = defaultdict(set)
    for p in group["reporting_plans"]:
        m = re.fullmatch(
            r"On Exchange (" + family + r" .+) SD RA([1-4])",
            p.get("plan_sponsor_name", ""),
        )
        if not m:
            continue
        require(
            p["plan_name"] == "Avera Health Plans: Individual On Exchange"
            and p["issuer_name"] == "Avera Health Plans"
            and p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "EIN",
            "Unexpected sponsor binding",
        )
        results[m[1]].add(m[2])
    return results


def run():
    directory = RAW / "mr60536SD-c57aa1dd7662908b"
    f = RAW / "plan-81320381ea60d1e0"
    require(
        digest(directory) == DIRECTORY
        and json.loads(directory.read_bytes())["plan_urls"] == [LINK]
        and digest(f) == ROSTER,
        "Roster drift",
    )
    roster = {
        p["plan_id"]: p
        for p in json.loads(f.read_bytes())
        if p["years"] == [2027] and p["plan_id"].startswith("60536SD")
    }
    require(len(roster) == 30, "Roster incomplete")
    areas = defaultdict(set)
    for a in puf("service-area"):
        require(
            a["PartialCounty"] == "No"
            and not a["ZipCodes"]
            and a["CoverEntireState"] == "No",
            "ZIP review needed",
        )
        areas[a["ServiceAreaId"]].add(a["County"])
    nets = {p["NetworkId"]: p["NetworkName"] for p in puf("network")}
    counties = json.loads(Path("site/us/data/SD.json").read_text())
    with open_file(INDEX) as stream:
        b = stream.read()
    require(hashlib.sha256(b).hexdigest() == INDEX, "Index changed")
    toc = json.loads(b)
    result = {}
    labels = {}
    db = sqlite3.connect(
        f"file:{ROOT}/reports/national-discovery/inventory.sqlite?mode=ro&immutable=1",
        uri=True,
    )
    try:
        for family, (_, _, _, _, ordinal, sha, *_) in SPECS.items():
            group = toc["reporting_structure"][ordinal]
            (file,) = group["in_network_files"]
            labels[family] = sponsors(group, family)
            url = file["location"].replace(BASE + "Avera/", BASE)
            require(
                db.execute("select sha from source where url=?", [url]).fetchall()
                == [(sha,)],
                "Conflicting filenames",
            )
            result[family] = {
                "ordinal": ordinal,
                "index_link": file["location"],
                "inventory_url": url,
                **inspect(family),
            }
        old = {
            (p, c): net
            for p, c, net in db.execute(
                "select plan,county,network from current_basket where issuer='60536'"
            )
        }
    finally:
        db.close()
    plans = {}
    for row in puf("plan-attributes"):
        pid = row["StandardComponentId"]
        if row["PlanId"] != pid + "-01":
            continue
        p = roster[pid]
        name = p["marketing_name"]
        family = name.split()[0]
        product, network, kind, allowed, *_ = SPECS[family]
        area = row["ServiceAreaId"]
        require(
            pid not in plans
            and row["HIOSProductId"] == pid[:10] == product
            and row["NetworkId"] == network
            and area in allowed
            and row["PlanType"] == kind
            and row["QHPNonQHPTypeId"] == "Both"
            and row["PlanMarketingName"] == name,
            "Plan mismatch",
        )
        require(
            p["network"] == [{"network_tier": family.upper()}]
            and p["plan_id_type"] == "HIOS-PLAN-ID"
            and pid in p["summary_url"]
            and p["last_updated_on"] == "2026-11-23",
            "Roster mismatch",
        )
        listed = sorted(areas[area])
        ratings = {counties[c][1] for c in listed}
        named = labels[family].get(name, set())
        plans[pid] = {
            "name": name,
            "family": family,
            "network": network,
            "network_label": nets[network],
            "service_area": area,
            "summary_url": p["summary_url"],
            "county": listed,
            "rating_areas": sorted(ratings),
            "sponsor_title_areas": sorted(named),
            "title_all_areas": ratings <= named,
            "unrouted": [c for c in listed if not old[pid, c]],
        }
    require(
        len(plans) == 30
        and len(old) == sum(len(p["county"]) for p in plans.values()) == 740,
        "Different roster",
    )
    return {
        "year": 2027,
        "checked": "2026-12-25",
        "directory": "https://www.ahsecure.net/CMS/index.json",
        "directory_sha256": DIRECTORY,
        "roster": LINK,
        "roster_sha256": ROSTER,
        "index": TOC,
        "index_sha256": INDEX,
        "pufs": PUF,
        "rates": result,
        "plans": plans,
        "title_matches": sum(x["title_all_areas"] for x in plans.values()),
        "unrouted": sum(len(x["unrouted"]) for x in plans.values()),
        "prices_added": 0,
        "limitations": "Sponsor names and areas only, EIN index. Duplicate names across EPO areas. Mixed settings and classes, no directory participation asserted.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))

"""Resolve the retained ND route against CMS and make a private conflict-free subset."""

import argparse
import csv
import gzip
import io
import json
import os
import subprocess
from pathlib import Path

from scripts.discovery_ky import digest, require
from scripts.discovery_mmo import SOURCES, records
from scripts.discovery_nd import PRODUCT
from scripts.discovery_nd_leads import summary
from scripts.discovery_nd_terms import FIELDS, HEADER

SBC_SHA = "98955fdb2be7dd9d30fa17b15ab1b4e7f02e8539b35608c0237d659bebef17c9"


def confirm(root, folder, roster):
    def take(name):
        file, _, sha = SOURCES[name]
        p = root / "raw" / file
        require(digest(p) == sha, "Changed PUF " + name)
        return [
            row
            for row in records(p)
            if row["IssuerId"] == "37160"
            and row["StateCode"] == "ND"
            and row["BusinessYear"] == "2027"
            and row["MarketCoverage"] == "Individual"
            and row["DentalOnlyPlan"] == "No"
        ]

    (net,) = [r for r in take("network") if r["NetworkId"] == "NDN001"]
    require(net["NetworkName"] == "Preferred Blue PPO-National", "Changed network")
    areas = take("area")
    (statewide,) = [r for r in areas if r["ServiceAreaId"] == "NDS001"]
    narrower = [r for r in areas if r["ServiceAreaId"] == "NDS004"]
    require(
        statewide["CoverEntireState"] == "Yes"
        and len(narrower) == 31
        and all(r["PartialCounty"] == "No" and not r["ZipCodes"] for r in narrower),
        "New county restrictions",
    )
    statewide_fips = sorted(json.loads(Path("site/us/data/ND.json").read_bytes()))
    areas = {"NDS001": statewide_fips, "NDS004": sorted(r["County"] for r in narrower)}
    selections = {}
    for row in take("attributes"):
        if row["HIOSProductId"] != PRODUCT or not row["PlanId"].endswith("-01"):
            continue
        pid = row["StandardComponentId"]
        plan = roster["plans"][pid]
        require(
            pid not in selections
            and row["PlanId"] == pid + "-01"
            and row["NetworkId"] == net["NetworkId"]
            and row["PlanMarketingName"] == plan["title"]
            and row["URLForSummaryofBenefitsCoverage"] == plan["sbc"]
            and areas[row["ServiceAreaId"]] == plan["fips"],
            "Unexpected 2027 offering",
        )
        selections[pid] = row["ServiceAreaId"]
    require(selections.keys() == roster["plans"].keys(), "Missing listings")
    p = folder / "0030.pdf"
    require(digest(p) == SBC_SHA, "Updated Bronze SBC")
    page = " ".join(
        subprocess.check_output(
            ["pdftotext", "-f", "1", "-l", "1", "-layout", p, "-"], text=True
        ).split()
    )
    require(
        "BCBSND: BlueCare Bronze 50 6000" in page
        and "01/01/2027" in page
        and "Plan Type: PPO" in page,
        "Changed SBC",
    )
    return {
        "sources": {k: SOURCES[k][1:] for k in ("network", "area", "attributes")},
        "network": net,
        "areas": selections,
        "bronze_0030": [roster["plans"]["37160ND2410030"]["sbc"], SBC_SHA],
        "conflict_resolution": "Use CMS 2027 -01 attributes, application page 6 and current issuer SBC for the product. Do not rely on the directory vendor's old BlueCard PPO label.",
    }


def save(root, folder):
    roster = json.loads((folder / "review.json").read_bytes())
    terms = json.loads((folder / "terms.json").read_bytes())
    evidence = confirm(root, folder, roster)
    rows = []
    result = summary(folder, rows)
    require(
        result == json.loads((folder / "leads.json").read_bytes()),
        "Different aggregate",
    )
    output = folder / "verified.csv.gz"
    columns = [
        "product",
        "plan_id",
        "service_area",
        "network",
        "updated",
        "tin_type",
        "billing_class",
        "arrangement",
        *FIELDS,
    ]
    claims = 0
    links = set()
    people = set()
    billing = set()
    os.umask(0o077)
    with (
        output.open("xb") as f,
        gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as stream,
        io.TextIOWrapper(stream, newline="") as txt,
    ):
        writer = csv.DictWriter(txt, columns)
        writer.writeheader()
        for r in rows:
            people.add(r["npi"])
            billing.add(r["billing_key"])
            info = terms["parts"][r["part"]]
            for pid, p in sorted(roster["plans"].items()):
                if r["county"] not in p["fips"]:
                    continue
                writer.writerow(
                    dict(
                        product=PRODUCT,
                        plan_id=pid,
                        service_area=evidence["areas"][pid],
                        network=HEADER,
                        updated=info["header"]["last_updated_on"],
                        tin_type="ein",
                        billing_class="professional",
                        arrangement="ffs",
                        **r,
                    )
                )
                claims += 1
                links.add((pid, r["county"], r["code"]))
    require(
        len(links) == result["combined"]["plan_county_codes"], "Different county leads"
    )
    return {
        "reviewed": "2026-12-25",
        "source_terms": len(rows),
        "npis": len(people),
        "billing_keys": len(billing),
        "expanded_rows": claims,
        "plan_county_codes": len(links),
        "sha256": digest(output),
        "aggregate": digest(folder / "leads.json"),
        "puf": evidence,
        "prices_added": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    print(json.dumps(save(**vars(parser.parse_args())), sort_keys=True, indent=2))

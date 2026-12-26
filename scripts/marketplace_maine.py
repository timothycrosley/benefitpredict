"""Maine withdrawal quarantine, design links and historical geography worklist."""

import csv
import html
import json
import re
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from scripts.marketplace_illinois import digest
from scripts.marketplace_kentucky import FILINGS, RAW, SOURCE, model, unique, urr
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CACHE = ROOT / "raw/national-coverage/me2027"
PRIOR = RAW / "mainesbepuf2026.zip"
STANDARD = Path("site/us/standards/ME2027.json")
COUNTIES = Path("site/us/data/ME.json")
INPUTS = {
    CACHE
    / "cho.html": "bc8be14899519d2b6144ea792406514a937344b2bd7b0953f9e7f5cab2c93558",
    CACHE
    / "plans.html": "04453bc72aef9cd937d9ca31c0bf6c0252d3cb1ca04cdca52f68e5bb97b7430d",
    PRIOR: "8366e430c262063acb0aff27d1450e63ec049236ce1af63aa1a5372585ab5f2d",
    STANDARD: "c843e6a21fcdb685d788a175bf15db4c6097f21f0fc88e218b59ebdbc4f90fb4",
}


def check_notices(cho, plans):
    def normalize(body):
        return " ".join(html.unescape(re.sub("<[^>]+>", " ", body)).split())

    require(
        "no individual health insurance coverage from CHO will be available in 2027"
        in normalize(cho)
        and "removal of Community Health Options (CHO) plans for 2027"
        in normalize(plans)
        and "no other insurance companies offering Platinum" in normalize(plans),
        "Review CoverME notices",
    )


def withdrew(pid, issuer, company):
    ids = (
        pid.startswith("33653ME"),
        issuer == "33653",
        company == "Maine Community Health Options",
    )
    require(all(ids) or not any(ids), "Conflicting CHO identity")
    return all(ids)


def county(r, index):
    fips = r["COUNTY"].split(" - ")[-1]
    require(
        r["PARTIAL COUNTY"] == "false"
        and r["COVER ENTIRE STATE"] == "false"
        and not r["ZIP CODE"]
        and index[fips][0] == r["COUNTY NAME"] + " County",
        "Review county scope",
    )
    return fips


def prior_counties(index, current):
    with ZipFile(PRIOR) as z:

        def read(table):
            with z.open(f"ME{table}05052026.csv") as f:
                for r in csv.DictReader(TextIOWrapper(f, encoding="cp1252")):
                    if (
                        r["STATE CODE"] == "ME"
                        and r["BUSINESS YEAR"] == "2026"
                        and r["ISSUER ID"] == "48396"
                        and r["MARKET COVERAGE"] == "Individual"
                    ):
                        yield r

        plans = unique(
            (
                r
                for r in read("Plans")
                if r["DENTAL ONLY PLAN"] == "No"
                and r["PLAN ID"].endswith("-01")
                and r["STANDARD COMPONENT ID"] in current
                and r["QHP NONQHP TYPE ID"] == "Both"
            ),
            lambda r: r["STANDARD COMPONENT ID"],
        )
        service = defaultdict(set)
        for r in read("ServiceAreas"):
            if r["DENTAL PLAN ONLY"] == "No" and r["SERVICE AREA ID"] in {
                p["SERVICE AREA ID"] for p in plans.values()
            }:
                c = county(r, index)
                area = r["SERVICE AREA ID"]
                require(c not in service[area], "Repeated county")
                service[area].add(c)
    return {pid: sorted(service[r["SERVICE AREA ID"]]) for pid, r in plans.items()}


def audit():
    for f, h in INPUTS.items():
        require(digest(f) == h, "Review source " + str(f))
    check_notices((CACHE / "cho.html").read_text(), (CACHE / "plans.html").read_text())
    index = json.loads(COUNTIES.read_bytes())
    data = json.loads(STANDARD.read_bytes())
    sbcs = unique(
        (r for r in data["harvard"] if r["variant"] == "standard"), lambda r: r["name"]
    )
    plans = urr("ME", 2027)
    areas = prior_counties(index, plans)
    with FILINGS.open() as f:
        catalog = unique(
            (
                r
                for r in csv.DictReader(f)
                if r["state"] == "ME" and r["year"] == "2027"
            ),
            lambda r: r["hios_id"],
        )
    require(
        plans.keys() == catalog.keys()
        and Counter(r["issuer"] for r in plans.values())
        == {"33653": 15, "48396": 24, "96667": 14},
        "Review ME issuer inventory",
    )
    listings = []
    leads = []
    for pid, p in plans.items():
        filing = catalog[pid]
        require(
            p["submission"] == filing["submission"] and p["metal"] == filing["metal"],
            "Catalog mismatch",
        )
        withdrawn = withdrew(pid, p["issuer"], filing["company"])
        row = {
            k: p[k]
            for k in ("hios_id", "name", "metal", "issuer", "serff", "submission")
        }
        row.update(
            status="withdrawn" if withdrawn else "availability unverified",
            verified_2027_offer=False,
        )
        listings.append(row)
        if withdrawn:
            row["withdrawal_source"] = "https://www.coverme.gov/cho"
            continue
        require(p["metal"] != "Platinum", "No remaining Platinum coverage")
        if p["issuer"] == "96667":
            if p["name"] in sbcs:
                row["sbc_by_title"] = sbcs[p["name"]]["source"]
            continue
        for c in areas[pid]:
            lead = {
                "county": c,
                "hios_id": pid,
                "geography_year": 2026,
                "verified_2027_offer": False,
            }
            # Pre-withdrawal observations are only a check of the historical geography hypothesis.
            sample = data["counties"][c]
            metal = p["metal"]
            if metal == "Gold" or (metal == "Bronze" and sample["carrier"] == "Anthem"):
                observed = sample["prices"][0 if metal == "Bronze" else 2]
                lead["diagnostic_difference_from_sample_cents"] = (
                    model(p, index[c][1], Decimal("1.278")) - observed
                )
            leads.append(lead)
    require(
        len(leads) == 128
        and Counter(r["county"] for r in leads) == dict.fromkeys(index, 8),
        "Historical worklist",
    )
    require(
        len(sbcs)
        == len({r["sbc_by_title"] for r in listings if "sbc_by_title" in r})
        == 12,
        "Design title matches",
    )
    return listings, leads


def run():
    listings, leads = audit()
    sources = [
        json.loads(line) for line in (CACHE / "attempts.jsonl").read_text().splitlines()
    ]
    summary = {
        "withdrawn": sum(r["status"] == "withdrawn" for r in listings),
        "filings": len(listings),
        "unverified_county_leads": len(leads),
        "base_design_links": sum("sbc_by_title" in r for r in listings),
        "verified_2027_offers": 0,
    }
    with reservation(3000000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="me-review-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for name, records in [("filings", listings), ("prior_county_leads", leads)]:
            (out / f"{name}.json").write_text(
                json.dumps(records, indent=2, sort_keys=True) + "\n"
            )
        report = {
            "summary": summary,
            "sources": sources,
            "inputs": {str(k): digest(k) for k in (*INPUTS, FILINGS, COUNTIES)},
            "urr": SOURCE[RAW / "urr2027.zip"],
            "prior": "https://www.cms.gov/files/zip/mainesbepuf2026.zip",
            "sample": "https://www.maineunitedhealth.com/2027-rates",
            "files": {p.name: digest(p) for p in out.glob("*.json")},
            "scope": "Exclude withdrawn plans. Prior-year geography and modeled differences from November sample ZIPs are leads only. No 2027 rate or availability claims.",
        }
        (out / "audit.json").write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
        print(out, summary)


if __name__ == "__main__":
    run()

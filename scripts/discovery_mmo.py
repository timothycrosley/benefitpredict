"""Bounded offline diagnostic for the 2026 to 2027 Medical Mutual issuer change.

No provider identifiers, individual amounts or descriptions leave the process.
"""

import argparse
import csv
import gzip
import io
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from urllib.parse import urljoin
from zipfile import ZipFile

import ijson

from .discovery_rates import digest, require

CMS = "https://download.cms.gov/marketplace-puf/2027/"
INDEX = "https://mrf.healthsparq.com/mmo-egress.nophi.kyruushsq.com/prd/mrf/MMO_I/MMO/latest_metadata.json"
BB = "https://mrf.healthsparq.com/mmo-egress.nophi.kyruushsq.com/prd/mrf/MMO_I/MMO/2026-12-01/inNetworkRates/2026-12-01_BB_Medical-Mutual-Of-Ohio.json.gz"
CERT = "https://www.medmutual.com/Individuals-and-Families/Certificate-Books"
OFFICE = {"99203", "99204", "99212", "99213", "99214", "99215"}
ZIP = Path("site/zip-areas.txt")
OH = Path("site/us/data/OH.json")
SOURCES = {
    "index": (
        "parity20/80627OH-039718bf933682d1",
        INDEX,
        "120c65c1d738e86b87c1ae2bbabe059384255cb20437bf945aea5da20c317a50",
    ),
    "rates": (
        "national-discovery/" + BB.split("/")[-1],
        BB,
        "c7feb356c7f9ee9295cc3a03b18e75458a8aa35730fb6ea6f54cc3feab8b31f0",
    ),
    "providers": (
        "parity20/provider-698247851422dc32",
        "https://providersearch.medmutual.com/providers.json",
        "5bb74bac33d7c44ee3b7ce029621f69f143986bdce5b3e55f482535b3a8b60e5",
    ),
    "attributes": (
        "parity20/plan-attributes-puf.zip",
        CMS + "plan-attributes-puf.zip",
        "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
    ),
    "network": (
        "parity20/network-puf.zip",
        CMS + "network-puf.zip",
        "974acf182f959439f335d747ebcf5c4ca1530c332eab44a932b619b1aeba20fc",
    ),
    "area": (
        "parity20/service-area-puf.zip",
        CMS + "service-area-puf.zip",
        "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
    ),
    "crosswalk": (
        "crosswalk.zip",
        CMS + "plan-id-crosswalk-puf.zip",
        "a88a48fe22ac5273e86d9bf10393cdd40db12a8d773bb38f4f5c22ad23192bb2",
    ),
    "cert": (
        "cert.html",
        CERT,
        "7a8cd8fe4c9cbb8280c7d446076a000e3c560b49c637d01c4cb4d3ad51941dca",
    ),
    "plans": (
        "plans.json",
        "https://providersearch.medmutual.com/plans.json",
        "59683e730418172458c24624e5a5eb91734d883be24e6ab6e872cebdc460af34",
    ),
}


def records(path):
    with ZipFile(path) as z:
        (name,) = z.namelist()
        with io.TextIOWrapper(z.open(name), encoding="utf-8-sig") as data:
            yield from csv.DictReader(data)


def exchange(path):
    for r in records(path):
        if (
            r["StateCode"],
            r["IssuerId"],
            r["BusinessYear"],
            r["MarketCoverage"],
            r["DentalOnlyPlan"],
        ) == ("OH", "80627", "2027", "Individual", "No"):
            yield r


def roster(paths):
    (net,) = exchange(paths["network"])
    (area,) = exchange(paths["area"])
    require(
        net["NetworkName"] == area["ServiceAreaName"] == "Individual HMO"
        and area["CoverEntireState"] == "Yes"
        and not area["ZipCodes"]
        and not area["PartialCounty"],
        "Review network and area",
    )
    current = {}
    html = (
        paths["cert"]
        .read_text()
        .split("<h4>MedMutual Individual HMO Network (MDM)</h4>", 1)[1]
        .split("<h4>", 1)[0]
    )
    for r in exchange(paths["attributes"]):
        pid = r["StandardComponentId"]
        require(
            r["QHPNonQHPTypeId"] == "Both"
            and pid.startswith("80627OH025")
            and r["NetworkId"] == net["NetworkId"] == "OHN001"
            and r["ServiceAreaId"] == area["ServiceAreaId"] == "OHS001",
            "Plan scope",
        )
        name = r["PlanMarketingName"]
        slug = re.sub(r"[$,]", "", name.removeprefix("MedMutual ").upper()).replace(
            " ", "-"
        )
        suffix = "-MDM" if slug.startswith("CATASTROPHIC-") else "-PD-MDM"
        target = f"/-/media/MedMutual/Files/Summary-of-Benefits/2027/IP-MMO/On-exchange/{slug}{suffix}.pdf"
        require(
            html.count('"' + target + '"') == 1
            and current.get(pid, {}).get("name", name) == name,
            "Certificate label or variant mismatch",
        )
        current[pid] = {"name": name, "certificate_by_name": urljoin(CERT, target)}
    prior = set()
    for item in json.loads(paths["index"].read_bytes())["files"]:
        if item["fileSchema"] != "IN_NETWORK_RATES":
            continue
        for plan in item["reportingPlans"]:
            if plan["planMarketType"] != "individual":
                continue
            pid = plan["planId"]
            require(
                pid.startswith("99969OH008")
                and plan["planIdType"] == "hios"
                and urljoin(INDEX, item["filePath"]) == BB,
                "Review changes to direct individual routes",
            )
            prior.add(pid)
    seen = set()
    excluded = set()
    for r in json.loads(paths["plans"].read_bytes()):
        pid = r["plan_id"]
        if pid in current or (pid in prior and 2026 in r["years"]):
            require(
                (2027 if pid in current else 2026) in r["years"]
                and r["network"] == [{"network_tier": "PREFERRED"}]
                and r["plan_id_type"] == "HIOS-PLAN-ID"
                and (pid not in current or current[pid]["name"] == r["marketing_name"]),
                "Directory disagreement",
            )
            seen.add(pid)
        elif 2027 in r["years"]:
            excluded.add(pid)
    require(
        len(current) == 10 and len(prior) == 13 and prior | current.keys() == seen,
        "Incomplete directory",
    )
    return current, prior, sorted(excluded)


def transitions(path, current, prior, counties):
    links = defaultdict(set)
    for r in records(path):
        old, new = r["PlanID_2026"], r["PlanID_2027"]
        if (
            r["State"] != "OH"
            or r["DentalPlan"] != "N"
            or old not in prior
            or new not in current
        ):
            continue
        require(
            r["IssuerID_2026"] == "99969"
            and r["IssuerID_2027"] == "80627"
            and r["ZipCode"] == "00000"
            and r["CrosswalkLevel"] == "1"
            and r["ReasonForCrosswalk"] == "2"
            and r["FIPSCode"] not in links[old, new],
            "Review changed enrollment mapping",
        )
        links[old, new].add(r["FIPSCode"])
    require(
        len(links) == len({o for o, n in links}) == 12
        and len({n for o, n in links}) == 6
        and all(f == counties for f in links.values()),
        "Review county transition",
    )
    for pid in current:
        current[pid]["prior_enrollment_only"] = sorted(o for o, n in links if n == pid)


def singles():
    zips = defaultdict(set)
    for line in ZIP.read_text().splitlines():
        _, _, codes, county = line.split("|")
        for code in codes.split():
            zips[code].add(county)
    return {z: next(iter(c)) for z, c in zips.items() if len(c) == 1}


def membership(person, expected):
    return {
        entry["plan_id"]
        for entry in person["plans"]
        if entry["plan_id"] in expected
        and entry["plan_id_type"] == "HIOS-PLAN-ID"
        and entry["network_tier"] == "PREFERRED"
        and expected[entry["plan_id"]] in entry["years"]
    }


def directory(path, current, prior):
    by_zip = singles()
    expected = {**dict.fromkeys(current, 2027), **dict.fromkeys(prior, 2026)}
    paths = defaultdict(set)
    kinds = defaultdict(set)
    roster = defaultdict(set)
    counts = Counter()
    dates = Counter()
    with path.open("rb") as data:
        for r in ijson.items(data, "item"):
            listed = membership(r, expected)
            dates[r["last_updated_on"]] += 1
            if not listed:
                continue
            key = str(r["npi"])
            if not re.fullmatch(r"[12][0-9]{9}", key):
                counts["invalid_npi"] += 1
                continue
            counts["listed"] += 1
            for pid in listed:
                roster[pid].add(key)
            if listed != expected.keys():
                counts["incomplete_record"] += 1
                continue
            kinds[key].add(r["type"])
            for a in r["addresses"]:
                if a.get("state") == "OH":
                    county = by_zip.get(str(a.get("zip"))[:5])
                    paths[key].add(
                        county if county and county.startswith("39") else None
                    )
    return (
        paths,
        kinds,
        {
            "records": dict(counts),
            "as_of": dict(dates),
            "per_id": {k: len(s) for k, s in roster.items()},
            "same_record_all": len(kinds),
            "oh_all": len(paths),
        },
    )


def office_price(p):
    if not (
        p["billing_class"] == "professional"
        and p["setting"] == "outpatient"
        and "11" in p.get("service_code", ())
        and not p.get("billing_code_modifier")
        and p["negotiated_type"] == "negotiated"
        and p["expiration_date"] >= "2026-12-01"
    ):
        return None
    cents = p["negotiated_rate"] * 100
    return int(cents) if cents > 0 and cents == int(cents) else None


def compare(path, locations, kinds):
    with gzip.open(path) as f:
        data = json.load(f, parse_float=Decimal)
    require(
        data["version"] == "2.2.1" and data["last_updated_on"] == "2026-12-01",
        "Unexpected disclosure",
    )
    references = {}
    for r in data["provider_references"]:
        rid = r["provider_group_id"]
        require(
            rid not in references and r["network_name"] == ["MEDMUTUAL INDIVIDUAL HMO"],
            "Mixed network",
        )
        group = set()
        for p in r["provider_groups"]:
            (npi,) = p["npi"]
            require(
                p["tin"]["type"] == "npi" and str(p["tin"]["value"]) == str(npi),
                "Review changed billing identity",
            )
            group.add(str(npi))
        references[rid] = group
    all_ids = set().union(*references.values())
    eligible = {
        k: next(iter(v))
        for k, v in locations.items()
        if len(v) == 1 and None not in v and kinds[k] == {"INDIVIDUAL"}
    }
    panel = {}
    for code in OFFICE:
        prices = defaultdict(set)
        for item in data["in_network"]:
            if (
                item["billing_code"],
                item["billing_code_type"],
                item["negotiation_arrangement"],
            ) != (code, "CPT", "ffs"):
                continue
            for offer in item["negotiated_rates"]:
                values = {
                    v
                    for p in offer["negotiated_prices"]
                    if (v := office_price(p)) is not None
                }
                if values:
                    for rid in offer["provider_references"]:
                        for npi in references[rid] & eligible.keys():
                            prices[npi].update(values)
        counties = Counter(eligible[k] for k, v in prices.items() if len(v) == 1)
        panel[code] = {
            "single_amount_npis": sum(counties.values()),
            "ambiguous_excluded": len(prices) - sum(counties.values()),
            "candidate_npis_by_county": dict(counties),
            "three_or_more_npis": sum(n >= 3 for n in counties.values()),
        }
    return {
        "references": len(references),
        "distinct_npis": len(all_ids),
        "all_id_directory_overlap": len(all_ids & kinds.keys()),
        "oh_directory_overlap": len(all_ids & locations.keys()),
        "individual_unambiguous_county": len(all_ids & eligible.keys()),
        "facility_oh": sum(
            kinds[n] == {"FACILITY"} for n in all_ids & locations.keys()
        ),
        "office_screen": panel,
    }


def run(raw, local, output):
    paths = {}
    for k, (name, _, sha) in SOURCES.items():
        paths[k] = (raw if "/" in name else local) / name
        require(digest(paths[k]) == sha, "New version of " + k)
    current, prior, excluded = roster(paths)
    counties = set(json.loads(OH.read_bytes()))
    require(len(counties) == 88, "OH counties")
    transitions(paths["crosswalk"], current, prior, counties)
    locations, kinds, counts = directory(paths["providers"], current, prior)
    screen = compare(paths["rates"], locations, kinds)
    result = {
        "sources": {
            k: {"url": url, "sha256": sha, "file": name}
            for k, (name, url, sha) in SOURCES.items()
        },
        "checked": "2026-12-25",
        "retained_directory_and_index": "2026-12-20",
        "local_zip_sha256": digest(ZIP),
        "direct_december_only": sorted(prior),
        "current_exchange": current,
        "directory_extra_excluded": excluded,
        "2027_network": "80627/OHN001 Individual HMO",
        "service_area": "OHS001",
        "counties": sorted(counties),
        "directory": counts,
        "december_screen": screen,
        "direct_2027": 0,
        "limits": "2026-12-01 BB prior HIOS only. Current certificate matches by name. Enrollment transition is not a contract. Only IDs on all 23 plans on the same provider record enter the comparison. NPI-as-billing fields, ZIP proxies and separate clinician NPIs do not verify independent billing organizations or exact practice sites. No facility price linkage.",
    }
    with output.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(counts)
    print({k: v for k, v in screen.items() if k != "office_screen"})
    print(
        {
            c: [v["single_amount_npis"], v["three_or_more_npis"]]
            for c, v in screen["office_screen"].items()
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "local", "output"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

"""Conservative Ohio billing check. Count only distinct, corroborated hospital sites."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from .discovery_mmo import SOURCES, membership
from .discovery_rates import digest, require

MATCH_SHA = "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9"
REG_SHA = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"
REVIEW_SHA = "301e84393dbbc870ea25b3d3d79af1a1f227761c9004fbd612d73df0834bc1e9"
SUFFIX = {
    "AVENUE": "AVE",
    "STREET": "ST",
    "ROAD": "RD",
    "BOULEVARD": "BLVD",
    "DRIVE": "DR",
    "PARKWAY": "PKWY",
    "NORTH": "N",
    "SOUTH": "S",
    "EAST": "E",
    "WEST": "W",
    "HIGHWAY": "HWY",
    "LANE": "LN",
}


def street(s):
    return tuple(SUFFIX.get(t, t) for t in re.findall(r"[0-9A-Z]+", (s or "").upper()))


def admitted(p):
    cents = p["negotiated_rate"] * 100
    return (
        p["billing_class"] == "institutional"
        and p["setting"] in ("both", "inpatient")
        and p["negotiated_type"] == "negotiated"
        and p["expiration_date"] >= "2026-12-25"
        and not p.get("billing_code_modifier")
        and not p.get("service_code")
        and cents >= 1
        and int(cents) == cents
    )


def screen(data, eligible):
    references = {}
    for ref in data["provider_references"]:
        require(ref["network_name"] == ["MEDMUTUAL INDIVIDUAL HMO"], "Mixed network")
        members = set()
        for g in ref["provider_groups"]:
            (npi,) = g["npi"]
            require(
                g["tin"]["type"] == "npi" and str(g["tin"]["value"]) == str(npi),
                "Dual billing identity",
            )
            members.add(str(npi))
        references[ref["provider_group_id"]] = members & eligible.keys()
    amounts = defaultdict(set)
    counts = Counter()
    for item in data["in_network"]:
        if (
            item["billing_code_type"] != "MS-DRG"
            or item["negotiation_arrangement"] != "ffs"
        ):
            continue
        code = item["billing_code"]
        for r in item["negotiated_rates"]:
            if not r["negotiated_prices"] or not all(
                admitted(p) for p in r["negotiated_prices"]
            ):
                counts["excluded_blocks"] += 1
                continue
            counts["qualifying_blocks"] += 1
            for rid in r["provider_references"]:
                for npi in references[rid]:
                    for p in r["negotiated_prices"]:
                        amounts[eligible[npi], code].add(
                            (p["negotiated_rate"], p["setting"], p["expiration_date"])
                        )
    links = Counter(
        (site[0], code) for (site, code), v in amounts.items() if len(v) == 1
    )
    return {
        "blocks": dict(counts),
        "facility_code_valid": sum(links.values()),
        "collisions": len(amounts) - sum(links.values()),
        "county_codes": {f"{county}/{code}": n for (county, code), n in links.items()},
        "three_distinct_sites": sum(n >= 3 for n in links.values()),
        "facilities_in_refs": len(set().union(*references.values())),
    }


def run(raw, report, registry, matches, out):
    require(
        digest(report) == REVIEW_SHA
        and digest(registry) == REG_SHA
        and digest(matches) == MATCH_SHA,
        "Evidence changed",
    )
    info = json.loads(report.read_bytes())
    targets = dict.fromkeys(info["direct_december_only"], 2026) | dict.fromkeys(
        info["current_exchange"], 2027
    )
    paths = {}
    for key in ("providers", "rates"):
        name, _, h = SOURCES[key]
        paths[key] = raw / name
        require(digest(paths[key]) == h, "New extract")
    db = duckdb.connect(
        config={"threads": 1, "memory_limit": "256MB", "max_temp_directory_size": "0GB"}
    )
    records = db.execute(
        """select h.npi,h.county,h.ccn,h.city,h.street,h.postal
       from read_parquet(?) h join read_parquet(?) r using(npi)
       where h.state='OH' and r.state='OH' and r.kind='2' and r.postal=h.postal
        and length(trim(r.organization))>2 and (r.county is null or h.county=r.county)
        and h.county is not null qualify count(*) over(partition by h.npi)=1""",
        [str(matches), str(registry)],
    ).fetchall()
    hospital = {
        npi: (county, ccn, city, street(s), postal)
        for npi, county, ccn, city, s, postal in records
    }
    approved = {}
    matches_by_npi = set()
    with paths["providers"].open("rb") as f:
        for p in ijson.items(f, "item"):
            npi = str(p["npi"])
            if (
                p["type"] != "FACILITY"
                or npi not in hospital
                or not "2025-12-25" <= p["last_updated_on"] <= "2026-12-25"
                or membership(p, targets) != targets.keys()
            ):
                continue
            matches_by_npi.add(npi)
            county, ccn, city, s, postal = hospital[npi]
            if s and any(
                a["state"] == "OH"
                and str(a["zip"])[:5] == postal
                and a["city"].strip().upper() == city.strip().upper()
                and street(a["address"]) == s
                for a in p["addresses"]
            ):
                approved[npi] = (county, ccn)
    with gzip.open(paths["rates"]) as f:
        result = screen(json.load(f, parse_float=Decimal), approved)
    result.update(
        registry_sha256=REG_SHA,
        hospital_sha256=MATCH_SHA,
        review_sha256=REVIEW_SHA,
        hospitals_registry=len(hospital),
        matched_directory_npi=len(matches_by_npi),
        full_site_npis=len(approved),
        limits="2026-12-01 prior network only. Each billing identity equals its own singleton NPI, so no independent clinician-to-biller bridge. All institutional settings are both. MS-DRG only for review. No CPT settings inferred and no price claims.",
    )
    with out.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(
        {k: v for k, v in result.items() if k != "county_codes"},
        len(result["county_codes"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "report", "registry", "matches", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

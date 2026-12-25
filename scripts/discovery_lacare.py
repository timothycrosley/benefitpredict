"""Resolve LA Care exchange footprints and bounded in-network leads offline."""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.discovery_california import PAST
from scripts.discovery_cdphp import ARCHIVE, MEMBERS, SITE
from scripts.discovery_continuity import historical, unique
from scripts.discovery_ky import rows
from scripts.discovery_rates import digest, require
from scripts.discovery_sc_tn import BASKET, LOCAL, PINS, RAW, REGISTRY, SSD, csv_records

ROOT = Path("build/discovery-lacare")
HOSPITAL = SSD / "reports/national-discovery/hospital-counties-vsna9bvi/matches.parquet"
FOOTPRINT = SITE / "CA27/06037.json"
MANIFEST = LOCAL / "parity20/manifest.csv"
FILINGS = LOCAL / "parity20/filings-2027.csv"
PORTAL = "https://transparency.lacare.org/"
BUCKET = "https://lac-transparency-prod.s3.amazonaws.com"
INDEX_PREFIX = "92815CA001000"
PIN = {
    LOCAL
    / "parity20/lac-validation.csv": "be7e6f6c88264b6e49bd24bc70d40873a69d0d0677a89d5b06b3a71048ab282e",
    MANIFEST: PINS[MANIFEST],
    BASKET: PINS[BASKET],
    FILINGS: "8d58d347019b129de892cbd360e643a6ca5ca40cf37c567d3b15afd53d6bd6a3",
    PAST: "8a6d606a6da66b6d61296416d720f0d6b7a2766b398f52757f6ebe3600c52225",
    ROOT / "portal": "f0c0f8d775a08484b1049866dbdcf6f70cfd9d04c0fdd7f010fb98bc0496b676",
    ROOT / "latest": "2036914c743f81afef381b15249928961cab54ff43dc6eb88695c2957605be30",
    HOSPITAL: "4e9f030f1ad93a42d143b8523008485b178611ec07e8ea4d0f9d68629d9ffae9",
}


def preliminary(issuer):
    hashes = {}
    with (
        ZipFile(ARCHIVE) as root,
        root.open("2026-10-20-RBIS.zip") as stream,
        ZipFile(stream) as rb,
    ):
        plans = unique(
            (
                r
                for r in rows(rb, "INSURANCE_PLAN", hashes)
                if r["HIOS Plan ID"][:5] in issuer
                and r["Market Coverage"] == "Individual"
                and r["Dental Only Plan"] == "No"
            ),
            lambda p: p["HIOS Plan ID"],
        )
        areas = defaultdict(set)
        for r in rows(rb, "ISSUER_SERVICE_AREA", hashes):
            if r["HIOS Issuer ID"] in issuer and r["Market"] == "Individual":
                areas[r["HIOS Issuer ID"], r["Service Area ID"]].add(r["County Name"])
    require(hashes == MEMBERS, "CMS members")
    return plans, areas


def coverage():
    source = json.loads(FOOTPRINT.read_bytes())
    catalog = unique(
        (v for v in source["plans"] if v["id"].startswith("92815")), lambda v: v["id"]
    )
    filing = unique(
        (
            v
            for v in csv_records("parity20/filings-2027.csv")
            if v["submission"] == "URR-92815CA-2027-10"
        ),
        lambda v: v["hios_id"],
    )
    past, networks, areas = historical(PAST, "CA", {"92815"})
    cms, _ = preliminary({"92815"})
    require(
        source["year"] == 2027
        and len(catalog) == 5
        and catalog.keys() == filing.keys() == past.keys(),
        "HIOS coverage",
    )
    require(
        set(networks) == {("92815", "CAN001")}
        and set(areas) == {("92815", "CAS001", "06037")},
        "Sole network and service area",
    )
    network = networks["92815", "CAN001"]["NETWORK NAME"].strip()
    zips = set(areas["92815", "CAS001", "06037"])
    require(len(zips) == 493 and network == "L.A. Care Covered", "Historical area")
    require(
        len(cms) == 4
        and all(
            v["Plan Effective Date"] == "2026-01-01"
            and v[r"QHP\Non QHP"] == "Off the Exchange"
            for v in cms.values()
        ),
        "Unexpected CMS reference",
    )
    scoped = {}
    for pid, v in catalog.items():
        require(
            re.fullmatch(INDEX_PREFIX + r"\d", pid)
            and v["design"] == filing[pid]["metal"]
            and set(v["zips"]) == zips
            and len(v["zips"]) == len(zips)
            and past[pid]["NETWORK ID"] == "CAN001"
            and past[pid]["SERVICE AREA ID"] == "CAS001",
            "Plan or ZIP break",
        )
        scoped[pid] = {
            "name": v["name"],
            "county": "06037",
            "design": v["design"],
            "submission": filing[pid]["submission"],
            "prior_network": "CAN001",
            "prior_name": network,
            "prior_area": "CAS001",
            "zip_count": len(zips),
            "seen_off_exchange_2026": pid in cms,
            "confirmed_2027_price": False,
        }
    return scoped, sorted(zips)


def indexes():
    manifest = unique(
        (
            r
            for r in csv_records("parity20/manifest.csv")
            if r["batch"] in {"la-indexes", "lacrates", "laretry"}
        ),
        lambda r: r["name"],
    )
    require(BUCKET in (ROOT / "portal").read_text(), "Unexpected issuer directory")
    xml = ET.parse(ROOT / "latest")
    entries = unique(
        (
            v
            for v in xml.findall("{*}Contents")
            if v.findtext("{*}Key").startswith("download/")
        ),
        lambda v: Path(v.findtext("{*}Key")).name,
    )
    sources = {}
    links = {}
    count = 0
    for key, m in manifest.items():
        if m["batch"] != "la-indexes":
            continue
        f = RAW / key
        require(
            digest(f) == m["sha256"] and m["source"].startswith(PORTAL + "download/"),
            "Index digest",
        )
        data = json.loads(f.read_bytes())
        require(
            data["reporting_entity_name"] == "LA_Care"
            and data["reporting_entity_type"] == "commercial"
            and key == "lacidx" + data["last_updated_on"],
            "Disclosure identity",
        )
        sources[key] = {
            "url": m["source"],
            "sha256": m["sha256"],
            "updated": data["last_updated_on"],
        }
        for r in data["reporting_structure"]:
            count += 1
            plans = r["reporting_plans"]
            require(
                {v["plan_name"] for v in plans}
                == {"COVERED CALIFORNIA", "LA CARE COVERED DIRECT"}
                and len(plans) == 2
                and all(
                    v["plan_id"] == INDEX_PREFIX
                    and v["plan_id_type"] == "hios"
                    and v["plan_market_type"] == "individual"
                    and v["issuer_name"] == "LA Care"
                    for v in plans
                ),
                "Index labels",
            )
            for part in r.get("in_network_files", []):
                name = Path(part["location"]).name
                require(
                    name not in links
                    and re.fullmatch(r"[SG]-CT\d+-innetwork-1\.json", name),
                    "Duplicate or irregular filename",
                )
                links[name] = {"index": key, "index_url": part["location"]}
    require(len(sources) == 6 and count == 342 and len(links) == 472, "Index set")
    return manifest, sources, links, entries


def sample(r):
    for prefix, limit in [("lac-S", 45000000), ("lac-G", 52000000)]:
        keep = [v for v in r if v["file"].startswith(prefix)]
        for v in sorted(
            keep,
            key=lambda v: (
                int(v["bytes"]) / int(v["positive_linked_dollars"]),
                v["file"],
            ),
        ):
            if int(v["bytes"]) <= limit:
                limit -= int(v["bytes"])
                yield v


def provider_groups(t):
    groups = {}
    for group in t["provider_references"]:
        key = group["provider_group_id"]
        ids = {
            str(n)
            for p in group["provider_groups"]
            for n in p.get("npi", [])
            if re.fullmatch(r"2\d{9}|1\d{9}", str(n))
        }
        if (
            key in groups
            or len(group["provider_groups"]) != 1
            or len(group["provider_groups"][0].get("npi", [])) != 1
        ):
            groups[key] = set()
        else:
            groups[key] = ids
    return groups


def eligible(price):
    if price.get("billing_class") != "institutional" or price.get(
        "negotiated_type"
    ) not in {"derived", "negotiated", "fee schedule"}:
        return False
    if price.get("setting") not in {"both", "outpatient"} or any(
        price.get("billing_code_modifier", [])
    ):
        return False
    if any(price.get(k) for k in ("additional_information", "service_code")):
        return False
    return price.get("negotiated_rate", 0) > 0 and date.fromisoformat(
        price["expiration_date"]
    ) >= date(2027, 1, 1)


def opportunities(t, codes, local):
    groups = provider_groups(t)
    for x in t["in_network"]:
        if (
            x.get("negotiation_arrangement") != "ffs"
            or x.get("billing_code_type") not in {"CPT", "HCPCS"}
            or x["billing_code"] not in codes
            or x.get("bundled_codes")
            or x.get("covered_services")
        ):
            continue
        for rate in x.get("negotiated_rates", []):
            refs = rate.get("provider_references", [])
            if len(refs) != 1 or len(groups.get(refs[0], ())) != 1:
                continue
            (npi,) = groups[refs[0]]
            if npi not in local:
                continue
            for price in rate.get("negotiated_prices", []):
                if eligible(price):
                    yield (
                        (x["billing_code"], npi),
                        (
                            price["negotiated_type"],
                            price["setting"],
                            price["negotiated_rate"],
                            price["expiration_date"],
                        ),
                    )


def sampled(manifest, sources, links, entries):
    valid = [
        v
        for v in csv_records("parity20/lac-validation.csv")
        if v["check"] == "candidate only" and v["index"]
    ]
    require(len(valid) == 269, "Prior candidates")
    samples = {}
    with duckdb.connect(
        ":memory:", config={"threads": 1, "memory_limit": "72MB", "temp_directory": ""}
    ) as db:
        codes = {
            x[0]
            for x in db.execute(
                "select code from read_parquet(?)", [str(BASKET)]
            ).fetchall()
        }
        local = {
            x[0]
            for x in db.execute(
                "select npi from read_parquet(?) where kind='2' and state='CA' and county='06037'",
                [str(REGISTRY)],
            ).fetchall()
        }
        hospitals = {
            x[0]
            for x in db.execute(
                "select npi from read_parquet(?) group by npi having count(distinct county)=1 and min(state)='CA' and min(county)='06037'",
                [str(HOSPITAL)],
            ).fetchall()
        }
    stats = Counter()
    scope = defaultdict(set)
    files = defaultdict(set)
    for row in sample(valid):
        key = row["file"]
        name = key.removeprefix("lac-")
        if name not in entries:
            stats["outside_visible_directory"] += 1
            continue
        link = links[name]
        m = manifest[key]
        f = RAW / key
        require(
            link["index"] == row["index"]
            and int(entries[name].findtext("{*}Size"))
            == int(m["bytes"])
            == f.stat().st_size
            and m["source"] == PORTAL + "download/" + name,
            "Advertised file",
        )
        b = f.read_bytes()
        require(hashlib.sha256(b).hexdigest() == m["sha256"], "Disclosure checksum")
        t = json.loads(b)
        require(
            t["reporting_entity_name"] == "LA_Care"
            and t["reporting_entity_type"] == "commercial",
            "Carrier",
        )
        samples[key] = dict(
            **link,
            source=m["source"],
            sha256=m["sha256"],
            updated=t["last_updated_on"],
            size=len(b),
        )
        stats["sampled_bytes"] += len(b)
        if t["last_updated_on"] != sources[row["index"]]["updated"]:
            stats["date_mismatch_files"] += 1
            continue
        for identity, rate in opportunities(t, codes, local):
            scope[identity].add(rate)
            files[identity].add(key)
    stats["conflicting_provider_code_keys"] = sum(len(v) > 1 for v in scope.values())
    summary = defaultdict(lambda: defaultdict(dict))
    accepted = defaultdict(set)
    for (code, npi), rates in scope.items():
        if len(rates) != 1:
            continue
        ((kind, setting, _amount, end),) = rates
        basis = f"{kind} / {setting} / {end}"
        group = summary[code][basis]
        group["registry_organizations"] = group.get("registry_organizations", 0) + 1
        if npi in hospitals:
            group["hospital_crosscheck"] = group.get("hospital_crosscheck", 0) + 1
        accepted[code, basis].update(files[code, npi])
    for (code, basis), keys in accepted.items():
        summary[code][basis]["files"] = sorted(keys)
    return samples, stats, summary


def main():
    for path, sha in PIN.items():
        require(digest(path) == sha, str(path))
    scoped, zips = coverage()
    manifest, sources, links, entries = indexes()
    files, stats, summary = sampled(manifest, sources, links, entries)
    data = {
        "plans": scoped,
        "zips": zips,
        "year": 2027,
        "catalog_sha256": digest(FOOTPRINT),
        "portal": PORTAL,
        "bucket": BUCKET,
        "public_listing_truncated": True,
        "inputs": {str(k): v for k, v in PIN.items()},
        "registry_sha256_inherited": PINS[REGISTRY],
        "cms": MEMBERS,
        "indexes": sources,
        "indexed_files": len(links),
        "outside_first_page": sorted(links.keys() - entries.keys()),
        "files": files,
        "stats": stats,
        "candidates_by_code": summary,
        "scope": "Historical individual product inference only. All five IDs share a truncated disclosure prefix. File association by portal filename only. No plan-level prices.",
    }
    out = ROOT / "audit.json"
    out.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    print(
        digest(out),
        len(files),
        stats,
        len(summary),
        sum(
            row.get("hospital_crosscheck", 0)
            for v in summary.values()
            for row in v.values()
        ),
    )


if __name__ == "__main__":
    main()

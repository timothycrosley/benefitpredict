"""Offline Georgia plan and provider comparisons. No national processing or release.

Match current directories separately from the historical rates. Export only
county-level evidence and source keys. No provider identifiers or prices leave
the comparisons.
"""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from compression import zstd
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_rates import digest, require
from scripts.national_address import street_keys

CARE = "60224"
ALLIANT = "83761"
NETWORK = {CARE: "fd88328b95eb2e1761e6", ALLIANT: "69fa82da2135ef07db40"}
AREAS = {CARE: {"60224GA001", "60224GA002"}, ALLIANT: {"83761GA004", "83761GA011"}}
DATES = {CARE: "2026-09-22", ALLIANT: "2026-11-08"}
DIRECTORY_DATES = {CARE: "2026-12-12", ALLIANT: "2026-12-15"}
INDEX = {
    CARE: "19f3ed9afee147b6cbb89cf3289a699303d6766f7ca5c9d485b1d2e8b8d597d7",
    ALLIANT: "b69eb348bc931342c54fb1fa895d41fc0b2e73601a5cec8bfd7337314e0cb21f",
}
FILES = {
    CARE: "60dcd15489015b3d316fad1b408f03a91556987a0b7a23ec1077e2de95d8321c",
    ALLIANT: "1058382c6181c42943fa3cb9619a539a66472f507fe5549ba7333a4148421e37",
}
DIR = {
    CARE: (
        "clinicians-4d29e3eb8d09c462",
        "5b86831fc944173e2141b6af0c0169ac503b3d309d9a0b581386a7c71dbd8aac",
    ),
    ALLIANT: (
        "clinicians-1bd25268604567fc",
        "619e85e30a5093323b292c568ab5110b8a421bd65d4d8ebce412a2ff9e955032",
    ),
}
HH_API = "https://data.cms.gov/provider-data/api/1/datastore/query/6jpm-sxkc/0?conditions%5B0%5D%5Bproperty%5D=state&conditions%5B0%5D%5Bvalue%5D=GA&conditions%5B0%5D%5Boperator%5D=%3D&limit=500"
HH_SHA = "4db3436b34bbcc24852df53f009d257369620ca00f0a611043437c9239ad912b"
SERVICES = {
    "97161": "physical_therapy",
    "97162": "physical_therapy",
    "97163": "physical_therapy",
    "97110": "physical_therapy",
    "97112": "physical_therapy",
    "97140": "physical_therapy",
    "97530": "physical_therapy",
    "97165": "occupational_therapy",
    "92507": "speech_pathology",
}
ANCHOR = "60224GA001000203"


def token(value):
    return re.sub("[^A-Z0-9]", "", value.upper())


def location(value):
    """Permit suffix and suite abbreviations. Never drop a suite."""
    street, *unit = re.split(r"\b(?:SUITE|STE)\b", value.upper())
    return {(key, tuple(token(u) for u in unit)) for key in street_keys(street)}


def hh_match(address, agencies):
    match = []
    for r in agencies:
        number = token(address["phone"])
        if (
            r["state"] == "GA"
            and address["state"] == "GA"
            and len(number) == 10
            and number == token(r["telephone_number"])
            and address["zip"][:5] == r["zip_code"]
            and token(address["city"]) == token(r["citytown"])
            and location(address["address"] + " " + (address.get("address_2") or ""))
            & location(r["address"])
        ):
            match.append(r)
    return match[0] if len(match) == 1 else None


def supported(r):
    return {
        code
        for code, service in SERVICES.items()
        if r["offers_" + service + "_services"] == "Yes"
    }


def input_index(root, issuer, urls, pids):
    h = INDEX[issuer]
    with zstd.open(root / "archive/blobs" / h[:2] / (h + ".json.zst"), "rb") as f:
        data = f.read(2000000)
    require(hashlib.sha256(data).hexdigest() == h, "Index changed")
    parsed = json.loads(data)
    source = urls[FILES[issuer]]
    (group,) = [
        g
        for g in parsed["reporting_structure"]
        if source in {f["location"] for f in g.get("in_network_files", [])}
    ]
    found = set()
    for p in group["reporting_plans"]:
        if p["plan_market_type"] != "individual" or p["plan_id_type"].lower() != "hios":
            continue
        k = p["plan_id"]
        if issuer == CARE and k in AREAS[CARE]:
            found.add(k)
        if issuer == ALLIANT and len(k) == 16 and k.endswith("01") and k[:14] in pids:
            require(k[:10] in AREAS[ALLIANT], "Separate Vitruvian")
            found.add(k[:14])
    if issuer == CARE:
        require(found == AREAS[CARE], "Incomplete CareSource disclosure")
    else:
        require(
            parsed["last_updated_on"] == "2026-11-28"
            and found == {k for k, v in pids.items() if v == "exact"},
            "Alliant evidence mismatch",
        )
    return {
        "index": urls[h],
        "sha256": h,
        "index_date": parsed.get("last_updated_on"),
        "index_ids": sorted(found),
        "price_url": source,
        "price_sha256": FILES[issuer],
        "price_date": DATES[issuer],
    }


def eligible(obj, pids):
    return frozenset(
        p["plan_id"]
        for p in obj["plans"]
        if p["plan_id_type"] == "HIOS-PLAN-ID"
        and 2027 in p["years"]
        and p["network_tier"] == "PREFERRED"
        and p["plan_id"] in pids
    )


def directory(path, issuer, pids, registry, hospitals, agencies, stats):
    """Require NPI, exact current plan, local address and relevant provider category."""
    matches = defaultdict(set)
    seen = set()
    facility = set()
    with path.open("rb") as f:
        for r in ijson.items(f, "item"):
            npi = r["npi"]
            if npi not in registry:
                continue
            plans = eligible(r, pids)
            if not plans:
                continue
            require(
                r["last_updated_on"] == DIRECTORY_DATES[issuer],
                "Directory vintage changed",
            )
            seen.add(npi)
            city, postal, county, tax = registry[npi]
            for a in r["addresses"]:
                if not (
                    a["state"] == "GA"
                    and token(city) == token(a["city"])
                    and postal == a["zip"][:5]
                ):
                    continue
                if npi in hospitals and r["type"] == "FACILITY":
                    fips, ccn, street = hospitals[npi]
                    if location(a["address"]) & location(street):
                        facility.add(npi)
                        if issuer == ALLIANT and any(
                            "Hospital" in t for t in r["facility_type"]
                        ):
                            matches[npi].add((fips, ccn, plans, frozenset()))
                if (
                    issuer == CARE
                    and r["type"] == "GROUP"
                    and "251E00000X" in tax.split()
                ):
                    agency = hh_match(a, agencies)
                    if agency:
                        stats["cms_home_health_addresses"] += 1
                        if county:
                            matches[npi].add(
                                (
                                    county,
                                    agency["cms_certification_number_ccn"],
                                    plans,
                                    frozenset(supported(agency)),
                                )
                            )
    stats["directory_npis"] = len(seen)
    stats["hospital_addresses"] = len(facility)
    stats["ambiguous_directory_sites"] = sum(
        len(items) > 1 for items in matches.values()
    )
    result = {k: next(iter(v)) for k, v in matches.items() if len(v) == 1}
    stats["eligible_npis"] = len(result)
    require(result, "No verified directory locations")
    return result


def references(rows, network, npis):
    result = defaultdict(set)
    for row in rows:
        require(row["network_name"] == network, "Network mismatch")
        for g in row["provider_groups"]:
            tin = g["tin"]
            for n in g["npi"]:
                if (
                    str(n) in npis
                    and tin["type"] == "ein"
                    and re.fullmatch(r"\d{9}", tin["value"])
                ):
                    result[row["provider_group_id"]].add((str(n), tin["value"]))
    return result


def checked_price(p, issuer):
    expected = "fee schedule" if issuer == CARE else "negotiated"
    if not (
        p["negotiated_type"] == expected
        and p["billing_class"] == "institutional"
        and not p.get("billing_code_modifier")
        and p["expiration_date"] >= "2026-12-25"
    ):
        return None
    pos = p.get("service_code") or []
    if issuer == CARE:
        if p.get("setting") != "" or pos:
            return None
    elif p.get("setting") != "both" or pos not in (["21"], ["21", "51", "61"]):
        return None
    cents = p["negotiated_rate"] * 100
    if not 100 <= cents <= 25000000 or cents != int(cents):
        return None
    return int(cents), ",".join(pos)


def source_rates(blob, issuer, locs, allowed):
    """Independently reconstruct scoped rows using each member's own group references."""
    result = set()
    if issuer == CARE:
        require(digest(blob) == FILES[issuer], "CareSource archive changed")
        with ZipFile(blob) as z:
            (index,) = [s for s in z.namelist() if s.endswith("index.json")]
            info = json.loads(z.read(index))
            require(
                info["plan_id"] == ANCHOR
                and info["last_updated_on"] == DATES[issuer]
                and len(info["in_network_files"]) == 10,
                "CareSource archive index",
            )
            for item in info["in_network_files"]:
                file = item["location"]
                with z.open(file) as f:
                    data = json.load(f, parse_float=Decimal)
                require(
                    data["plan_id"] == ANCHOR
                    and data["last_updated_on"] == DATES[issuer]
                    and data["plan_market_type"] == "Individual"
                    and len(data["in_networks"]) == item["in_network_count"],
                    "CareSource part",
                )
                groups = references(
                    data["provider_references"],
                    "Georgia Health Insurance Exchange - Medical",
                    locs,
                )
                for entry in data["in_networks"]:
                    code = entry["billing_code"]
                    if (
                        entry["billing_code_type"] != "CPT"
                        or entry["negotiation_arrangement"] != "ffs"
                        or code not in allowed
                    ):
                        continue
                    for p in entry["negotiated_rates"]:
                        amount = checked_price(p, issuer)
                        if amount:
                            for ref in entry["provider_references"]:
                                result.update(
                                    (npi, tin, code, *amount)
                                    for npi, tin in groups.get(ref, ())
                                    if code in locs[npi][3]
                                )
                del data
    else:
        with zstd.open(blob, "rb") as f:
            require(
                hashlib.file_digest(f, "sha256").hexdigest() == FILES[issuer],
                "Alliant source changed",
            )
        with zstd.open(blob, "rb") as f:
            groups = references(
                ijson.items(f, "provider_references.item"),
                ["Alliant Health Plans"],
                locs,
            )
        with zstd.open(blob, "rb") as f:
            for entry in ijson.items(f, "in_network.item"):
                code = "MS-DRG-" + entry["billing_code"]
                if (
                    entry["billing_code_type"] != "MS-DRG"
                    or entry["negotiation_arrangement"] != "ffs"
                    or code not in allowed
                ):
                    continue
                for unit in entry["negotiated_rates"]:
                    for p in unit["negotiated_prices"]:
                        amount = checked_price(p, issuer)
                        if amount:
                            for ref in unit["provider_references"]:
                                result.update(
                                    (npi, tin, code, *amount)
                                    for npi, tin in groups.get(ref, ())
                                )
    return result


def retained(db, locs, allowed, issuer):
    db.execute(
        "create temp table scoped as select distinct npi,tin,provider_group_id from providers where npi in (select unnest(?))",
        [list(locs)],
    )
    first = issuer == CARE
    params = [
        "CPT" if first else "MS-DRG",
        "fee schedule" if first else "negotiated",
        list(allowed) if first else [k.removeprefix("MS-DRG-") for k in allowed],
    ]
    found = db.execute(
        """select distinct npi,tin,billing_code,round(negotiated_rate*100)::bigint,service_codes
       from rates join rate_providers using(rate_group_id) join scoped using(provider_group_id)
       where billing_code_type=? and negotiated_type=? and billing_class='institutional' and modifiers=''
       and billing_code in (select unnest(?)) and negotiated_rate between 1 and 250000""",
        params,
    ).fetchall()
    return {
        (n, t, c if first else "MS-DRG-" + c, v, pos)
        for n, t, c, v, pos in found
        if (not first or c in locs[n][3])
    }


def matched_sites(data, locs, stats):
    """Require a single organization per NPI and a single amount per facility and code."""
    tins = defaultdict(set)
    charges = defaultdict(set)
    for n, t, c, v, pos in data:
        tins[n].add(t)
        fips, ccn, _, _ = locs[n]
        charges[fips, ccn, c].add((t, v, pos))
    sites = defaultdict(set)
    for n, t, c, v, pos in data:
        fips, ccn, plans, _ = locs[n]
        if len(tins[n]) != 1 or len(charges[fips, ccn, c]) != 1:
            continue
        sites[fips, c, pos].add((ccn, plans))
    stats["conflicting_site_codes"] = sum(len(v) > 1 for v in charges.values())
    stats["retained_site_codes"] = sum(len(v) for v in sites.values())
    return sites


def run(root, siteproof, report, sources, manifest, hh, out, issuer):
    care = issuer == CARE
    price = FILES[issuer]
    prior = root / "normalized/national-20261220" / price
    raw = root / "raw/parity20"
    blob = (
        root / "archive/blobs" / price[:2] / (price + (".zip" if care else ".json.zst"))
    )
    folder = raw / DIR[issuer][0]
    registry = root / "staging/national-providers-20261220/registry.parquet"
    catalog = root / "staging/broad-20261223/release/GA/plans.parquet"
    inputs = {
        str(p): digest(p)
        for p in [
            sources,
            manifest,
            registry,
            catalog,
            folder,
            siteproof / "matches.parquet",
            report / "measures.parquet",
            report / "basket.parquet",
            prior / "meta.json",
            *(
                prior / (k + ".parquet")
                for k in ("providers", "rates", "rate_providers")
            ),
        ]
    }
    proof = json.loads((siteproof / "evidence.json").read_bytes())
    require(
        inputs[str(registry)] == proof["registry"]
        and inputs[str(siteproof / "matches.parquet")] == proof["sha256"],
        "CMS address review changed",
    )
    require(
        inputs[str(folder)] == DIR[issuer][1]
        and json.loads((prior / "meta.json").read_bytes())["last_updated_on"]
        == DATES[issuer],
        "Retained files changed",
    )
    with manifest.open() as f:
        (directory_url,) = [
            r["source"] for r in csv.DictReader(f) if r["sha256"] == DIR[issuer][1]
        ]
    with sources.open() as f:
        urls = {r["sha256"]: r["source_without_query"] for r in csv.DictReader(f)}
    agencies = []
    if care:
        inputs[str(hh)] = digest(hh)
        require(inputs[str(hh)] == HH_SHA, "CMS list changed")
        payload = json.loads(hh.read_bytes())
        agencies = payload["results"]
        require(len(agencies) == payload["count"] == 105, "Incomplete CMS list")
    stats = Counter()
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "105MB",
            "temp_directory": "",
            "max_temp_directory_size": "0GB",
            "preserve_insertion_order": "false",
        }
    ) as db:
        for name in ("providers", "rates", "rate_providers"):
            db.read_parquet(str(prior / (name + ".parquet"))).create_view(name)
        db.read_parquet(str(siteproof / "matches.parquet")).create_view("hospital")
        db.read_parquet(str(registry)).create_view("registry")
        db.read_parquet(str(catalog)).create_view("catalog")
        db.read_parquet(str(report / "measures.parquet")).create_view("measures")
        db.read_parquet(str(report / "basket.parquet")).create_view("basket")
        offers = db.execute(
            """select m.plan_id,m.county,m.evidence,m.local_services,m.network,c.network_name
            from measures m join catalog c using(plan_id,county,network,evidence)
            where m.state='GA' and m.candidate and c.year=2027 and m.network=? order by 1,2""",
            [NETWORK[issuer]],
        ).fetchall()
        plans = {pid: ev for pid, c, ev, _, _, _ in offers}
        require(
            len({(pid, c) for pid, c, *_ in offers}) == len(offers)
            and all(p[:10] in AREAS[issuer] for p in plans),
            "Review catalog",
        )
        route = input_index(root, issuer, urls, plans)
        allowed = {r[0] for r in db.execute("select code from basket").fetchall()}
        allowed &= (
            SERVICES.keys() if care else {k for k in allowed if k.startswith("MS-DRG-")}
        )
        require(len(allowed) == 9, "Basket revision")
        selected = {
            n: (city, postal, county, tax)
            for n, city, postal, county, tax in db.execute("""select npi,city,postal,county,tax from registry
             semi join providers using(npi) where state='GA' and kind='2'""").fetchall()
        }
        hospitals = {
            n: (c, k, s)
            for n, c, k, s in db.execute("""select npi,county,ccn,street from hospital
            semi join providers using(npi) where state='GA'""").fetchall()
        }
        stats.update(registry_npis=len(selected), hospital_npis=len(hospitals))
        locs = directory(folder, issuer, plans, selected, hospitals, agencies, stats)
        local = retained(db, locs, allowed, issuer)
    amounts = source_rates(blob, issuer, locs, allowed)
    require(
        amounts and local == amounts,
        f"Amount discrepancy {len(local)} vs {len(amounts)} ({len(local - amounts)} missing, {len(amounts - local)} extra)",
    )
    stats["matched_amounts"] = len(amounts)
    sites = matched_sites(amounts, locs, stats)
    records = []
    for pid, c, evidence, prior_count, network, label in offers:
        stats["offered"] += 1
        if not prior_count:
            stats["previously_empty"] += 1
        codes = defaultdict(set)
        pos_codes = set()
        for (fips, code, pos), values in sites.items():
            if c != fips:
                continue
            hospitals_for_plan = {ccn for ccn, ids in values if pid in ids}
            if hospitals_for_plan:
                codes[code].update(hospitals_for_plan)
                pos_codes.add(pos)
        if not codes:
            continue
        group = (
            "product only"
            if care
            else "exact prior index ID"
            if pid in route["index_ids"]
            else "hold absent index ID"
        )
        stats[group] += 1
        stats[group + " services"] += len(codes)
        if prior_count == 0:
            stats[group + " empty pairs"] += 1
            stats[group + " empty services"] += len(codes)
        records.append(
            {
                "issuer": issuer,
                "hios_id": pid,
                "county": c,
                "year": 2027,
                "state": "GA",
                "network": network,
                "network_name": label,
                "prior_services": prior_count,
                "scope": group,
                "services": "|".join(sorted(codes)),
                "distinct_sites_per_code": "|".join(
                    str(len(codes[k])) for k in sorted(codes)
                ),
                "pos": "|".join(sorted(pos_codes)),
                "basis": "fee schedule" if care else "negotiated",
                "snapshot": DATES[issuer],
                "source_sha256": price,
                "directory_date": DIRECTORY_DATES[issuer],
                "tier": "PREFERRED",
                "verified_2027_price": False,
            }
        )
    require(records, "No geography overlap")
    out.mkdir(parents=True, exist_ok=False)
    csv_path = out / "opportunities.csv"
    with csv_path.open("x", newline="") as f:
        w = csv.DictWriter(f, list(records[0]))
        w.writeheader()
        w.writerows(records)
    note = (
        "CareSource files show variant 03 of the 2026 Gold anchor only. Network product association is inferred. Home health agency office counties need not be service territories. No setting is specified. Do not present these fee schedules as office visits. Exclude the Ohio-header nonspecific file and all numeric code types."
        if care
        else "Alliant setting is both. Require MS-DRG, institutional negotiated amount and POS including 21. Additional POS 51 and 61 do not establish inpatient-only service. Hold all IDs missing from the 01 index. No Vitruvian affiliation inferred."
    )
    metadata = {
        "checked": "2026-12-25",
        "summary": stats,
        "route": route,
        "directory": directory_url,
        "directory_date": DIRECTORY_DATES[issuer],
        "inputs": inputs,
        "cms_hospital_evidence": proof,
        "home_health": HH_API if care else None,
        "files": {"opportunities.csv": digest(csv_path)},
        "limitations": [
            note,
            "Historical rate and exact 2027 directory comparisons only. No provider identity or prices exported. Zero verified 2027 pricing gains.",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(metadata, sort_keys=True, indent=2) + "\n"
    )
    print(issuer, stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("issuer", choices=[CARE, ALLIANT])
    for name in ("root", "siteproof", "report", "sources", "manifest", "hh", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))

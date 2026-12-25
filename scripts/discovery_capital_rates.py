"""Serial, aggregate-only Capital Blue individual-file parity test."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import takewhile
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_ky import digest, require
from scripts.discovery_ok import CODES

INDEX = "https://mrf.healthsparq.com/capbc-egress.nophi.kyruushsq.com/prd/mrf/CAPBC_I/CAPBC/2026-12-01/tableOfContents/2026-12-01_Capital-Blue_index.json.gz"
INDEX_SHA = "73aeaa7329f81188e3e8973d32335db2bd1edf2353d9fcc172d3977bd0915c2d"
REPORT = "49ff59aec05ee9f7b7a147382a89fd14beb7c6202dd494960957203bdf36458c"
FILES = {
    0: ("3610001", "e27f992a9cae56bb8cf682a7c3826ee01dc3781ff87f52c6acb37602014aa58b"),
    5: ("3610008", "4394d0d883cd982c4390d825a9184ccb413e1251dd7838cec70180b415cf1f87"),
}


def routes(index):
    out = {}
    employer = set()
    for i, group in enumerate(index["reporting_structure"]):
        for plan in group["reporting_plans"]:
            if plan["plan_market_type"] != "individual":
                continue
            require(
                plan["plan_id_type"] == "ein"
                and plan["issuer_name"] == "Capital Blue"
                and i not in out,
                "Review new HIOS scope",
            )
            employer.add(plan["plan_id"])
            key, sha = FILES[i]
            (url,) = [
                u["location"]
                for u in group["in_network_files"]
                if u["location"].startswith("https://mrf.healthsparq.com/")
            ]
            require(url.endswith("_" + key + "_Capital-Blue.json.gz"), "New source")
            out[i] = {
                "url": url,
                "sha256": sha,
                "file_id": key,
                "shared_group_rows": len(group["reporting_plans"]) - 1,
            }
    require(
        out.keys() == FILES.keys() and len(employer) == 1, "Different issuer schedules"
    )
    return out


def addresses(root, allowed):
    src = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(src) == REGISTRY_SHA, "Changed registry")
    sites = defaultdict(set)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "84MB", "temp_directory": ""}
    ) as db:
        db.execute("create temp table prefixes(role varchar,prefix varchar)")
        db.executemany(
            "insert into prefixes values (?,?)",
            [
                (r, p)
                for r in {
                    name
                    for c in CODES
                    for name, mod, places in wa.rules("CPT", c)
                    if not mod and "11" in places
                }
                for p in ROLES[r]
            ],
        )
        for n, c, r in db.execute(
            """select distinct npi,county,role from (
            select npi,county,unnest(string_split(tax,' ')) spec from read_parquet(?)
            where state='PA' and kind='1' and county in (from unnest(?)) and regexp_full_match(npi,'1[0-9]{9}'))
            join prefixes on starts_with(spec,prefix)""",
            [str(src), sorted(allowed)],
        ).fetchall():
            sites[int(n)].add((c, r))
    return sites


def match_price(item, p, office=False):
    pos = tuple(p.get("service_code") or ())
    amount = Decimal(p.get("negotiated_rate") or 0) * 100
    eligible = (
        item.get("negotiation_arrangement") == "ffs"
        and p.get("billing_class") == "professional"
        and p.get("negotiated_type") in ("negotiated", "fee schedule", "derived")
        and not p.get("billing_code_modifier")
        and p.get("additional_information") in ("", None, "null")
        and (
            (office and p.get("setting") == "both" and pos == ("11",))
            or (not office and p.get("setting") == "outpatient" and "11" in pos)
        )
        and p.get("expiration_date", "") >= "2027-01-01"
        and amount.is_finite()
        and amount >= 20
        and amount == int(amount)
    )
    if eligible:
        return p["negotiated_type"], p["expiration_date"], ",".join(pos), int(amount)


def scan(stream, sites, office=False):
    events = ijson.parse(stream)
    refs = takewhile(lambda e: e[:2] != ("provider_references", "end_array"), events)
    seen = set()
    reference = defaultdict(set)
    networks = Counter()
    tin_types = Counter()
    for ref in ijson.items(refs, "provider_references.item"):
        gid = ref["provider_group_id"]
        label = tuple(sorted(set(ref.get("network_name") or [])))
        require(gid not in seen and label, "Broken reference")
        seen.add(gid)
        networks[",".join(label)] += 1
        for provider in ref["provider_groups"]:
            tin = provider["tin"]
            tin_types[tin["type"]] += 1
            value = str(tin["value"])
            if tin["type"] == "ein" and re.fullmatch("[0-9]{2}-?[0-9]{7}", value):
                org = int(value.replace("-", ""))
                if not org:
                    continue
            elif (
                office and tin["type"] == "npi" and re.fullmatch("[12][0-9]{9}", value)
            ):
                # Distinct namespace for a billing NPI. Never count it as an EIN.
                org = -int(value)
            else:
                continue
            for n in provider["npi"]:
                npi = int(n) if str(n).isdigit() else 0
                if npi in sites:
                    reference[gid].add((org, npi, label))
    signatures = Counter()
    counts = Counter()
    terms = defaultdict(set)
    code_basis = Counter()
    for item in ijson.items(events, "in_network.item"):
        counts["objects"] += 1
        if (
            item.get("billing_code_type") != "CPT"
            or item.get("billing_code") not in CODES
        ):
            continue
        code = item["billing_code"]
        counts["target_objects"] += 1
        for term in item["negotiated_rates"]:
            for p in term["negotiated_prices"]:
                sig = (
                    item.get("negotiation_arrangement"),
                    p.get("billing_class"),
                    p.get("negotiated_type"),
                    p.get("setting"),
                    p.get("expiration_date"),
                    bool(p.get("billing_code_modifier")),
                    bool(p.get("additional_information") not in (None, "", "null")),
                    tuple(p.get("service_code") or ()),
                )
                signatures[sig] += 1
                code_basis[code, p.get("negotiated_type")] += 1
                counts["target_prices"] += 1
                if price := match_price(item, p, office):
                    counts["filtered"] += 1
                    for gid in term.get("provider_references", []):
                        require(gid in seen, "Unresolved group")
                        if gid in reference:
                            terms[gid].add((code, *price))
    require(
        seen and counts["objects"] and stream.read(1) == b"", "Incomplete rate stream"
    )
    roles = {
        code: {r for r, m, places in wa.rules("CPT", code) if not m and "11" in places}
        for code in CODES
    }
    candidates = {}
    conflict = set()
    amounts = {}
    for gid, prices in terms.items():
        for org, npi, nets in reference[gid]:
            for code, basis, expiry, pos, cents in prices:
                for county, role in sites[npi]:
                    if role not in roles[code]:
                        continue
                    k = (org, county, role, code, basis)
                    if amounts.setdefault(k, cents) != cents:
                        conflict.add(k)
                    candidates[(*k, npi, expiry, pos, nets)] = cents
    accepted = {k: v for k, v in candidates.items() if k[:5] not in conflict}
    return {
        "counts": counts,
        "typed_references": tin_types,
        "groups": len(seen),
        "networks": networks,
        "conflict_keys": len(conflict),
        "eligible_rows": len(accepted),
        "target_signatures": [
            {"fields": k, "count": v} for k, v in signatures.most_common()
        ],
        "code_basis": [
            {"code": c, "basis": b, "count": n}
            for (c, b), n in sorted(code_basis.items())
        ],
    }, accepted


def compare(a, b):
    shared = 0
    equal = 0
    totals = defaultdict(lambda: (set(), set()))
    typed = Counter()
    for k, amount in a.items():
        if k not in b:
            continue
        shared += 1
        org, county, role, code, basis, npi, expiry, pos, nets = k
        identity = (
            "ein" if org > 0 else "npi_same" if -org == npi else "billing_npi_only"
        )
        typed[identity + "_shared"] += 1
        if b[k] != amount:
            continue
        equal += 1
        typed[identity + "_equal"] += 1
        orgs, npis = totals[identity, county, role, code, basis, expiry, pos, nets]
        orgs.add(org)
        npis.add(npi)
    return {
        "shared": shared,
        "same_amount": equal,
        "different_amount": shared - equal,
        "typed_parity": typed,
        "county_leads": [
            {
                "identity": identity,
                "county": county,
                "role": role,
                "code": code,
                "basis": basis,
                "expiry": expiry,
                "pos": pos,
                "networks": nets,
                "orgs": len(orgs) if identity == "ein" else None,
                "billing_identifiers": len(orgs),
                "npis": len(npis),
            }
            for (identity, county, role, code, basis, expiry, pos, nets), (
                orgs,
                npis,
            ) in sorted(totals.items())
        ],
    }


def audit(root, folder, office=False):
    path = root / "raw/parity20/45127PA-c7382f83bd88e47d"
    report = folder / "review.json"
    require(
        digest(path) == INDEX_SHA and digest(report) == REPORT,
        "Changed identity evidence",
    )
    files = routes(json.loads(gzip.decompress(path.read_bytes())))
    county = {
        c
        for p in json.loads(report.read_bytes())["exchange"].values()
        for c in p["fips"]
    }
    require(len(county) == 21, "Check service region")
    sites = addresses(root, county)
    results = {}
    for i, info in files.items():
        sha = info["sha256"]
        src = root / "archive/blobs" / sha[:2] / (sha + ".gz")
        require(digest(src) == sha, "Changed archive")
        with gzip.open(src) as f:
            stats, results[i] = scan(f, sites, office)
            info["expanded_bytes"] = f.tell()
        info.update(stats)
    return {
        "sources": files,
        "scope": "both_POS11" if office else "outpatient_includes_POS11",
        "index": [INDEX, INDEX_SHA],
        "registry": REGISTRY_SHA,
        "plan_review": REPORT,
        "pricing_scope": "shared EIN only, no HIOS or tier claim",
        "new_prices": 0,
        **compare(results[0], results[5]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--office", action="store_true")
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, indent=2))

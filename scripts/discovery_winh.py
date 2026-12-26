"""Screen six retained professional disclosures for Network Health Wisconsin."""

import argparse
import csv
import io
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from benefitpredict.regions.wa.king.services import WHO
from scripts.discovery_ga_facilities import location, token
from scripts.discovery_rates import digest, require
from scripts.discovery_wellmark import PUF, REG

DATA = "https://data.networkhealth.com/"
PRICE = DATA + "price-transparency/nhpricetransparency_"
PAGE = "https://networkhealth.com/individual/transparency"
BROCHURE = "https://networkhealth.com/__assets/pdf/individual-family-plans/2027individualbrochure.pdf"
ZIP_SHA = "8f0e06e4df810031d82b013f066af9a3a8b95d553eafed6549ef63a89580096f"
PROVIDER = (
    Path.home()
    / ".cache/benefitpredict/national-20261212/providers/ed2af55205e2d8eaeb30.json"
)
MEMBERS = {"C00500", "C00530", "C01561", "C01615", "C01713", "C01953"}
CODES = {
    "99204": "specialist",
    "99214": "specialist",
    "90791": "mental",
    "90834": "mental",
    "90837": "mental",
    "90847": "mental",
}
DATE = "2026-11-23"


def index(text):
    # The issuer published comma-separated root objects without enclosing brackets.
    entities = json.loads("[" + text + "]")
    (issuer,) = [
        v
        for v in entities
        if v["reporting_entity_name"].strip() == "Network Health Plan"
    ]
    (structure,) = issuer["reporting_structure"]
    plans = sorted(
        p["plan_name"].strip()
        for p in structure["reporting_plans"]
        if p["plan_market_type"] == "Individual"
        and p["plan_id_type"] == "EIN"
        and p["plan_id"] == "391442058"
    )
    require(
        plans == ["NHP_HPN_NE", "NHP_HPN_SE", "NHP_IFP_HMO", "NHP_IFP_POS"],
        "Check individual entries",
    )
    (ref,) = structure["in_network_files"]
    require(ref["location"] != PRICE + "in_network.zip", "Reassess source association")
    return {"individual_aliases": plans, "index_reference_only": ref["location"]}


def puf(path):
    with (
        ZipFile(path) as z,
        io.TextIOWrapper(z.open(path.stem + ".csv"), encoding="utf-8-sig") as stream,
    ):
        for r in csv.DictReader(stream):
            if (
                r["IssuerId"] == "81413"
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(
                    r["StateCode"] == "WI" and r["BusinessYear"] == "2027",
                    "Review year",
                )
                yield r


def catalogue(paths):
    (net,) = puf(paths["network"])
    require(
        net["NetworkId"] == "WIN001" and net["NetworkName"] == "WI NE and SE",
        "Check network",
    )
    areas = defaultdict(set)
    for r in puf(paths["service-area"]):
        require(
            r["CoverEntireState"] == "No"
            and r["PartialCounty"] == "No"
            and not r["ZipCodes"],
            "Review partial county",
        )
        areas[r["ServiceAreaId"]].add(r["County"])
    require(
        set(areas) == {"WIS001", "WIS002"}
        and all(len(a) == 6 for a in areas.values())
        and not areas["WIS001"] & areas["WIS002"],
        "Review service area",
    )
    carrier = {}
    for r in json.loads(paths["plans"].read_bytes()):
        if 2027 in r["years"]:
            pid = r["plan_id"]
            require(
                pid not in carrier
                and r["plan_id_type"] == "HIOS-PLAN-ID"
                and r["network"] == [{"network_tier": "PREFERRED"}],
                "Check HIX plan tier",
            )
            carrier[pid] = r
    pairs = {}
    for r in puf(paths["plan-attributes"]):
        if not r["PlanId"].endswith("-01"):
            continue
        pid = r["StandardComponentId"]
        area = r["ServiceAreaId"]
        ref = carrier[pid]
        require(
            r["PlanId"] == pid + "-01"
            and r["HIOSProductId"] == pid[:10]
            and r["PlanType"] == "HMO"
            and r["QHPNonQHPTypeId"] == "Both"
            and r["MultipleInNetworkTiers"] == "No"
            and r["NetworkId"] == net["NetworkId"]
            and r["PlanBrochure"] == BROCHURE,
            "Unexpected plan",
        )
        for county in areas[area]:
            require((pid, county) not in pairs, "Duplicate offering")
            pairs[pid, county] = {
                "plan_id": pid,
                "county": county,
                "network_id": net["NetworkId"],
                "area": area,
                "cms_name": r["PlanMarketingName"],
                "issuer_name": ref["marketing_name"],
                "issuer_updated": ref["last_updated_on"],
                "plan_tier": "PREFERRED",
            }
    require(
        len(pairs) == 156 and len({k[0] for k in pairs}) == 26,
        "Review marketplace scope",
    )
    return pairs


def approved(item, p):
    cents = p["negotiated_rate"] * 100
    return (
        item["negotiation_arrangement"] == "ffs"
        and item["billing_code_type"] == "CPT"
        and item["billing_code"] in CODES
        and p["negotiated_type"] in ("negotiated", "fee schedule")
        and p["billing_class"] == "professional"
        and not p.get("billing_code_modifier")
        and not p.get("additional_information")
        and "11" in p.get("service_code", [])
        and p["expiration_date"] == "9999-12-31"
        and cents >= 20
        and int(cents) == cents
    )


def disclosures(path):
    terms = []
    with ZipFile(path) as archive:
        for member in sorted(MEMBERS):
            stem = "nhpricetransparency_in_network_professional_" + member
            with ZipFile(io.BytesIO(archive.read(stem + ".zip"))) as inner:
                require(inner.namelist() == [stem + ".json"], "Unexpected contract")
                with inner.open(stem + ".json") as f:
                    header = f.read(250).split(b'"in_network":')[0]
                    require(
                        b'"reporting_entity_name":"Network Health"' in header
                        and b'"last_updated_on":"2026-11-23"' in header,
                        "Rate issuer or date",
                    )
                with inner.open(stem + ".json") as f:
                    for i, item in enumerate(ijson.items(f, "in_network.item")):
                        if item["billing_code"] not in CODES:
                            continue
                        for j, rate in enumerate(item["negotiated_rates"]):
                            for k, p in enumerate(rate["negotiated_prices"]):
                                if not approved(item, p):
                                    continue
                                for g, group in enumerate(rate["provider_groups"]):
                                    tin = group["tin"]
                                    if (
                                        tin["type"] == "ein"
                                        and re.fullmatch(r"\d{9}", tin["value"])
                                        and len(set(tin["value"])) > 1
                                    ):
                                        terms.append(
                                            (
                                                {
                                                    "member": member,
                                                    "item": i,
                                                    "rate": j,
                                                    "price": k,
                                                    "group": g,
                                                    "code": item["billing_code"],
                                                    "basis": p["negotiated_type"],
                                                    "cents": int(
                                                        100 * p["negotiated_rate"]
                                                    ),
                                                    "updated": DATE,
                                                    "expires": p["expiration_date"],
                                                    "pos": "11",
                                                },
                                                set(map(str, group["npi"])),
                                            )
                                        )
    require({t["member"] for t, _ in terms} == MEMBERS, "Review filter")
    return terms


def local(paths, pairs, terms):
    wanted = set.union(*(s for _, s in terms))
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "50MB", "max_temp_directory_size": "0GB"}
    ) as db:
        offered = db.execute(
            "select plan_id,county from read_parquet(?) where year=2027 and left(plan_id,5)='81413'",
            [str(paths["prior"])],
        ).fetchall()
        require(sorted(offered) == sorted(pairs), "Review candidate")
        rows = db.execute(
            "select npi,kind,county,postal,city,tax,organization from read_parquet(?) where state='WI' and county in (select unnest(?)) and npi in (select unnest(?))",
            [str(paths["registry"]), sorted({k[1] for k in pairs}), sorted(wanted)],
        ).fetchall()
    require(len({r[0] for r in rows}) == len(rows), "Multiple registry records")
    return {r[0]: r[1:] for r in rows}


def roles(tax, specialties):
    result = set()
    specs = set(specialties)
    if any(code.startswith(WHO["specialist"]) for code in tax.split()) and specs & {
        "Orthopaedic Surgery",
        "Surgery-Hand",
    }:
        result.add("specialist")
    if (
        any(code.startswith(WHO["mental"]) for code in tax.split())
        and "Behavioral Health" in specs
    ):
        result.add("mental")
    return result


def directory(path, registry, pairs):
    evidence = defaultdict(list)
    aliases = defaultdict(set)
    with path.open("rb") as f:
        for row in ijson.items(f, "item"):
            npi = row["npi"]
            if npi not in registry:
                continue
            kind, county, postal, city, tax, org = registry[npi]
            if kind == "1" and row["type"] == "INDIVIDUAL":
                valid = roles(tax, row["specialty"])
                if not valid:
                    continue
            elif kind == "2" and org and row["type"] == "FACILITY":
                valid = {"billing"}
            else:
                continue
            plans = set()
            for plan in row["plans"]:
                pid = plan["plan_id"]
                if (
                    plan["plan_id_type"] == "HIOS-PLAN-ID"
                    and 2027 in plan["years"]
                    and (pid, county) in pairs
                ):
                    aliases[pid].add(plan["network_tier"])
                    if plan["network_tier"].startswith("PRESTIGE"):
                        plans.add(pid)
            if not plans:
                continue
            sites = set()
            for a in row["addresses"]:
                if (
                    a["state"] == "WI"
                    and a["zip"][:5] == postal
                    and token(a["city"]) == token(city)
                    and a["address"]
                ):
                    sites.update(
                        location(a["address"] + " " + (a.get("address_2") or ""))
                    )
            if sites:
                evidence[npi].append(
                    (
                        sites,
                        plans,
                        valid,
                        row["last_updated_on"],
                        ", ".join(row.get("facility_type", [])),
                    )
                )
    return evidence, aliases


def match(terms, registry, evidence):
    found = []
    for term, npis in terms:
        role = CODES[term["code"]]
        local = sorted(n for n in npis if n in evidence)
        for org in local:
            kind, county, postal, city, _, label = registry[org]
            if kind != "2":
                continue
            linked = defaultdict(set)
            for sites, plans, _, day, types in evidence[org]:
                for n in local:
                    if registry[n][:4] != ("1", county, postal, city):
                        continue
                    for other, available, valid, date, _ in evidence[n]:
                        if role in valid and sites & other:
                            for pid in plans & available:
                                linked[pid].add((n, date, day, types))
            for pid, hits in sorted(linked.items()):
                dates = sorted({x for r in hits for x in r[1:3]})
                found.append(
                    {
                        **term,
                        "plan_id": pid,
                        "county": county,
                        "role": role,
                        "organization_npi": org,
                        "name": label,
                        "postal": postal,
                        "facility_labels": " | ".join(sorted({h[3] for h in hits})),
                        "clinicians": len({h[0] for h in hits}),
                        "first_directory_update": dates[0],
                        "last_directory_update": dates[-1],
                    }
                )
    return found


def run(root, docs, out):
    raw = root / "raw/parity20"
    paths = {
        "toc": docs / "toc.json",
        "brochure": docs / "brochure.pdf",
        "page": raw / "81413WI-90cd283464324843",
        "index": raw / "mr81413WI-1499c763140551dc",
        "plans": raw / "plan-26dd604bbaef51de",
        "providers": PROVIDER,
        "zip": root / "raw/marketplace-dec19/blobs/8f" / (ZIP_SHA + ".zip"),
        "registry": root / "staging/national-providers-20261220/registry.parquet",
        "prior": root / "staging/broad-20261223/release/WI/plans.parquet",
        **{k: raw / (k + "-puf.zip") for k in PUF},
    }
    inputs = {k: digest(p) for k, p in paths.items()}
    fixed = {
        **PUF,
        "zip": ZIP_SHA,
        "registry": REG,
        "toc": "0ee4670e03e71db6cf84dc1f92067dfdbb6c73dc929f19594fb1a5601b1e2965",
        "brochure": "aa7176a9c8ec25a69ce644fee62fb3988340acb362f297fe3d4e9d987682b6a6",
        "providers": "374dff0b96c0eaae5f3c3fd7bb83237ad38ded45e63c35eecf20807fba7c5bc7",
        "plans": "5830e61df3c607d349465a4eefce0e9ad0fdde3fbb2815042f4fdf857bac489a",
        "index": "33dc40ad815ca3c36533edc7e7e8e59801f59c29aad6ccdaf78b84122f32f0f9",
        "page": "f12ae0281b7f21a69b1656224cd55ab3c9543dfdd908fb8a380e41438733f9a4",
    }
    require(all(inputs[k] == v for k, v in fixed.items()), "Review changed source")
    refs = {
        "toc": PRICE + "table_of_contents.json",
        "zip": PRICE + "in_network.zip",
        "brochure": BROCHURE,
        "page": PAGE,
        **{k: DATA + "hix/" + k + ".json" for k in ("index", "plans", "providers")},
        **{
            k: "https://download.cms.gov/marketplace-puf/2027/" + k + "-puf.zip"
            for k in PUF
        },
    }
    hix = json.loads(paths["index"].read_bytes())
    require(
        hix["provider_urls"] == [refs["providers"]]
        and hix["plan_urls"] == [refs["plans"]]
        and all(refs[k] in paths["page"].read_text() for k in ("toc", "zip")),
        "Check publisher links",
    )
    text = subprocess.check_output(
        ["pdftotext", "-f", "3", "-l", "3", paths["brochure"], "-"], text=True
    )
    require(
        "combined across northeast and southeast Wisconsin" in " ".join(text.split()),
        "Check common network",
    )
    info = index(paths["toc"].read_text())
    pairs = catalogue(paths)
    terms = disclosures(paths["zip"])
    registry = local(paths, pairs, terms)
    evidence, aliases = directory(PROVIDER, registry, pairs)
    hits = match(terms, registry, evidence)
    require(hits, "No direct provider evidence")
    out.mkdir(parents=True, exist_ok=False)
    outputs = {}
    for filename, rows in [
        (
            "offerings.csv",
            [
                {**row, "provider_tiers": " | ".join(sorted(aliases[pid]))}
                for (pid, _), row in sorted(pairs.items())
            ],
        ),
        ("review.csv", hits),
    ]:
        p = out / filename
        with p.open("x", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        outputs[filename] = {"sha256": digest(p), "rows": len(rows)}
    summary = {
        k: len({tuple(h[c] for c in k.split()) for h in hits})
        for k in (
            "organization_npi",
            "plan_id",
            "county",
            "plan_id county",
            "plan_id county code",
            "member",
            "code",
        )
    }
    metadata = {
        "checked": "2026-12-25",
        "issuer": "81413",
        "state": "WI",
        "year": 2027,
        "network": "WIN001",
        "urls": refs,
        "inputs": {k: {"path": str(p), "sha256": inputs[k]} for k, p in paths.items()},
        "outputs": outputs,
        "summary": summary,
        **info,
        "limits": "Historical rates only. Targeted subgroup of 6 of 227 professional files. No HIOS in rate headers. Producer TOC is mixed-market and references a different URL. Carrier directory uses marketing aliases distinct from the single plans rate tier. Organization NPI supports billing group identity only. No confirmed price-to-plan links.",
    }
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(metadata, sort_keys=True, indent=2) + "\n")
    print(summary, outputs, digest(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/mnt/benefitpredict"))
    parser.add_argument("--docs", type=Path, default=Path("build/discovery-winh"))
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))

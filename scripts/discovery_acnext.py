"""Check 2027 Caritas Next market plans against November 2026 individual admissions.

Use exact on-exchange identifiers and corroborated hospital locations. This
isolated review never imports raw files or writes to the integration inventory.
"""

import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from compression import zstd
from decimal import Decimal
from pathlib import Path

import duckdb
import ijson

from scripts.discovery_mmo import SOURCES, records
from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import CROSSWALK, REG, REPORT, aliases, legal
from scripts.discovery_uhchosp import valid_site
from scripts.discovery_uhcnj import BASKET
from scripts.wa_storage import ROOT

CARRIERS = {
    "SC": "73107",
    "FL": "67926",
    "NC": "17414",
    "LA": "38246",
    "DE": "72760",
    "IN": "11003",
    "OH": "10337",
}
INDEXES = {
    "SC": "4b3f9713f782d6131bd912045d0fa7cd885b4cf725bc1d80512e8ac29c68165f",
    "FL": "039a26d3298c6e9d1e6d9f462603c8c5679b5460d5e166ac6bb4f2147ea99b23",
    "NC": "705842ae89bc6c489a8faadc7979ddc4a207a4c2505888f70da71253f594223f",
    "LA": "899cfcdc78598a49393f7ca8f18b0955b57edc7dde5d115a8a6f75b50348f103",
    "DE": "fdcb0f0eea7aa5584d47b143647c7967b2901c4f2838c5f2a0f47791475e5d37",
}
DIRECTORIES = {
    "FCNEXT": (
        "654b8c9ebe45874d",
        "0f113e447466a3a8cd4c1acc6e236ed5545eafe01d2f55ac10dd0de80c01b5d4",
    ),
    "ACNEXT": (
        "a8f7b8f21a8519e1",
        "dc1bd2941207811b450df7949c5aba4284c7dbbfe78c2e3a4d3d24335ec33f1e",
    ),
}
DAY = "2026-11-25"
PRICE_FIELDS = {
    "negotiated_type",
    "negotiated_rate",
    "expiration_date",
    "billing_class",
    "setting",
}


def eligible(r, p):
    if (
        r["billing_code_type"] != "MS-DRG"
        or r["negotiation_arrangement"] != "ffs"
        or r["billing_code_type_version"] != "2026"
        or not re.fullmatch("[0-9]{3}", r["billing_code"])
        or r["billing_code"] == "000"
        or set(p) != PRICE_FIELDS
        or p["negotiated_type"] != "negotiated"
        or p["billing_class"] != "institutional"
        or p["setting"] != "inpatient"
        or p["expiration_date"] != "9999-12-31"
    ):
        return False
    amount = Decimal(p["negotiated_rate"])
    return 1 <= amount <= 250000 and int(amount * 100) == amount * 100


def pufs(inputs, inventory):
    def rows(kind):
        rel, url, sha = SOURCES[kind]
        p = ROOT / "raw" / rel
        require(digest(p) == sha, "CMS snapshot")
        inputs[kind] = {"url": url, "sha256": sha}
        for r in records(p):
            if (
                r["IssuerId"] == CARRIERS.get(r["StateCode"])
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(r["BusinessYear"] == "2027", "CMS year")
                yield r

    network = {r["NetworkId"]: r["NetworkName"] for r in rows("network")}
    areas = defaultdict(set)
    for r in rows("area"):
        require(
            not r["ZipCodes"] and r["PartialCounty"] != "Yes",
            "Unreviewed partial county",
        )
        if r["CoverEntireState"] == "Yes":
            require(r["StateCode"] == "DE", "Unexpected statewide")
            areas[r["ServiceAreaId"]].update(["10001", "10003", "10005"])
        else:
            areas[r["ServiceAreaId"]].add(r["County"])
    plans = {}
    for r in rows("attributes"):
        if not r["PlanId"].endswith("-01") or r["QHPNonQHPTypeId"] not in {
            "Both",
            "On the Exchange",
        }:
            continue
        s = r["StateCode"]
        pid = r["StandardComponentId"]
        require(
            r["PlanId"] == pid + "-01"
            and pid not in plans
            and pid[:10] == r["HIOSProductId"]
            and r["PlanType"] == "HMO"
            and r["PlanEffectiveDate"] == "2027-01-01"
            and r["PlanExpirationDate"] == "2027-12-31"
            and network[r["NetworkId"]] == f"ACNEXT {s} HMO",
            "Unreviewed identity",
        )
        counties = dict(
            inventory.execute(
                "select county,services from offering where plan=? and name=?",
                (pid, network[r["NetworkId"]]),
            )
        )
        require(
            counties.keys() == areas[r["ServiceAreaId"]] and counties,
            "Listing mismatch",
        )
        plans[pid] = {
            "name": r["PlanMarketingName"],
            "status": r["IsNewPlan"],
            "network": r["NetworkId"],
            "area": r["ServiceAreaId"],
            "county_services": counties,
        }
    return plans


def hospital_hits(plans, sites, inputs):
    cases = defaultdict(set)
    for label, (key, sha) in DIRECTORIES.items():
        path = ROOT / "raw/parity20" / ("provider-" + key)
        require(digest(path) == sha, "Provider directory drift")
        inputs[label] = {
            "url": f"https://s3.us-west-2.amazonaws.com/prd2-directory-generation-service-machine-readable-json/{label}/providers.json",
            "sha256": sha,
        }
        with path.open("rb") as f:
            for row in ijson.items(f, "item"):
                npi = row.get("npi")
                if row.get("type") != "FACILITY" or npi not in sites:
                    continue
                s, *site = sites[npi]
                county = site[0]
                if row.get("last_updated_on") != "2026-12-18" or not valid_site(
                    row, s, site
                ):
                    continue
                roles = sorted(
                    t for t in row.get("facility_type", []) if "hospital" in t.lower()
                )
                if not roles:
                    continue
                for p in row["plans"]:
                    pid = p["plan_id"]
                    if (
                        pid not in plans
                        or pid[5:7] != s
                        or county not in plans[pid]["county_services"]
                    ):
                        continue
                    if (
                        p.get("years") == [2027]
                        and p["plan_id_type"] == "HIOS-PLAN-ID"
                        and p["network_tier"] == "PREFERRED"
                    ):
                        cases[npi, pid].add((row["facility_name"], ", ".join(roles)))
    return cases


def source(db, sha):
    (path,) = db.execute("select path from asset where sha=?", (sha,)).fetchone()
    with zstd.open(path) as f:
        b = f.read(5_000_000)
    require(hashlib.sha256(b).hexdigest() == sha, "Raw source verification failed")
    return json.loads(b, parse_float=Decimal)


def names_agree(a, b):
    def expand(s):
        return legal(re.sub(r"\bCTR\b", "CENTER", s.upper().replace("&", " AND ")))

    return bool(a and b and expand(a) and expand(a) == expand(b))


def route(db, st, plans, refs):
    sha = INDEXES[st]
    index = source(db, sha)
    (url,) = db.execute("select url from insurer_index where sha=?", (sha,)).fetchone()
    require(index["last_updated_on"] == DAY, "Changed TOC")
    refs[sha] = {"url": url, "state": st, "date": DAY}
    for number, section in enumerate(index["reporting_structure"]):
        current = {}
        for p in section["reporting_plans"]:
            pid = p["plan_id"]
            if (
                pid in plans
                and pid[5:7] == st
                and p["plan_id_type"] == "HIOS"
                and p["plan_market_type"] == "Individual"
                and p["plan_name"].endswith(" On")
            ):
                require(pid not in current, "Duplicate exchange plan")
                current[pid] = p["plan_name"]
        for file in section.get("in_network_files", []):
            loc = file["location"]
            signed = list(
                db.execute("select distinct sha from source where url=?", (loc,))
            )
            if len(signed) != 1 or not current:
                continue
            file_sha = signed[0][0]
            refs[file_sha] = {
                "url": loc,
                "toc": sha,
                "position": number,
                "identities": current,
            }
            yield file_sha, current


def terms(db, plans, refs, hospitals, issues):
    rows = defaultdict(list)
    for st in INDEXES:
        for sha, current in route(db, st, plans, refs):
            try:
                d = source(db, sha)
            except json.JSONDecodeError:
                issues["invalid JSON, repair results separate"] += 1
                continue
            require(d["last_updated_on"] == DAY, "Rate month")
            keys = {r["provider_group_id"]: r for r in d["provider_references"]}
            require(len(keys) == len(d["provider_references"]), "Duplicate group")
            for j, r in enumerate(d["in_network"]):
                if r["billing_code_type"] != "MS-DRG":
                    continue
                for k, block in enumerate(r["negotiated_rates"]):
                    for g in block["provider_references"]:
                        if g not in keys:
                            issues["unresolved provider reference"] += 1
                            continue
                        group = keys[g]
                        if (
                            group["network_name"] != [f"ACFC {st} Exchange ({st}EX)"]
                            or len(group["provider_groups"]) != 1
                        ):
                            issues["panel or group"] += 1
                            continue
                        b = group["provider_groups"][0]
                        if (
                            len(b["npi"]) != 1
                            or b["tin"]["type"] != "ein"
                            or not re.fullmatch(r"\d{9}", b["tin"]["value"])
                        ):
                            issues["multiple NPIs or billing identity"] += 1
                            continue
                        npi = str(b["npi"][0])
                        if npi not in hospitals or hospitals[npi][0] != st:
                            continue
                        prices = block["negotiated_prices"]
                        for pid in current:
                            key = (pid, npi, "MS-DRG-" + r["billing_code"])
                            if len(prices) != 1 or not eligible(r, prices[0]):
                                rows[key].append(None)
                            else:
                                rows[key].append(
                                    (
                                        sha,
                                        j,
                                        k,
                                        g,
                                        b["tin"]["value"],
                                        b["tin"]["business_name"],
                                        int(prices[0]["negotiated_rate"] * 100),
                                    )
                                )
    return rows


def flat_panels(rows):
    """Flag one repeated amount across unrelated DRGs at one site in one file."""
    panels = defaultdict(lambda: defaultdict(set))
    for row in rows:
        key = tuple(row[k] for k in ("sha256", "group_id", "npi"))
        panels[key][row["cents"]].add(row["code"])
    return [
        {
            "source": key[0],
            "group_id": key[1],
            "npi": key[2],
            "amount_cents": amount,
            "codes": len(codes),
        }
        for key, amounts in sorted(panels.items())
        if len(amounts) == 1
        for amount, codes in amounts.items()
        if len(codes) > 1
    ]


def run(out):
    inputs = {}
    refs = {}
    issues = Counter()
    evidence = json.loads((CROSSWALK / "evidence.json").read_bytes())
    require(
        digest(CROSSWALK / "matches.parquet") == evidence["sha256"]
        and digest(REG) == evidence["registry"]
        and digest(BASKET)
        == "8f8762277c43e4a2d353afade4144050a215b3064bd9eb4382f73088774bf254",
        "CMS location or basket drift",
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "300MB", "max_temp_directory_size": "0GB"}
    ) as d:
        basket = {
            r[0]
            for r in d.execute(
                "select code from read_parquet(?)", [str(BASKET)]
            ).fetchall()
        }
        sites = {}
        reg = {}
        for npi, org, s, c, ccn, z, city, street in d.execute(
            """select h.npi,n.organization,h.state,h.county,h.ccn,h.postal,h.city,h.street
            from read_parquet(?) h join read_parquet(?) n using(npi,state,city,postal)
            where n.kind='2' and (n.county is null or n.county=h.county)""",
            [str(CROSSWALK / "matches.parquet"), str(REG)],
        ).fetchall():
            if s in CARRIERS:
                require(npi not in sites, "Ambiguous NPI")
                sites[npi] = (s, c, ccn, z, city, street)
                reg[npi] = org
    with sqlite3.connect(
        (REPORT / "inventory.sqlite").as_uri() + "?mode=ro", uri=True
    ) as inv:
        plans = pufs(inputs, inv)
        rates = terms(inv, plans, refs, sites, issues)
    names = aliases(set(sites), inputs)
    hits = hospital_hits(plans, sites, inputs)
    survivors = []
    price_sites = Counter()
    for (pid, npi, code), values in sorted(rates.items()):
        state, county, ccn, z, city, street = sites[npi]
        if not hits.get((npi, pid)):
            issues["no exact 2027 facility, county and address"] += 1
            continue
        if len(values) != 1 or values[0] is None:
            issues["conflicting, conditional, duplicate or invalid amount"] += 1
            continue
        sha, j, k, g, _tin, biz, cents = values[0]
        rec = plans[pid]
        title = refs[sha]["identities"][pid]
        normalized = (
            title.removesuffix(" On")
            .replace("AC First Choice Next ", "First Choice Next ")
            .replace("AC Next ", "AmeriHealth Caritas Next ")
        )
        title_match = normalized == rec["name"].split(" +")[0].strip()
        price_sites[state, county, npi, biz, reg[npi]] += 1
        if not (
            names_agree(biz, reg[npi])
            or any(names_agree(biz, v) for v, day in names[npi])
        ):
            issues["unconfirmed billing name"] += 1
            continue
        survivors.append(
            {
                "state": state,
                "county": county,
                "plan_id": pid,
                "network": rec["network"],
                "title_agrees": title_match,
                "prior_services": rec["county_services"][county],
                "npi": npi,
                "organization": reg[npi],
                "billing_name": biz,
                "ccn": ccn,
                "zip": z,
                "city": city,
                "street": street,
                "facility": " | ".join(sorted({name for name, role in hits[npi, pid]})),
                "roles": " | ".join(sorted({role for name, role in hits[npi, pid]})),
                "code": code,
                "cents": cents,
                "basket_unit": code in basket,
                "sha256": sha,
                "item": j,
                "block": k,
                "group_id": g,
            }
        )
    flat = flat_panels(survivors)
    flags = {(item["source"], item["group_id"], item["npi"]) for item in flat}
    survivors = [
        r for r in survivors if (r["sha256"], r["group_id"], r["npi"]) not in flags
    ]
    out.mkdir(exist_ok=False, parents=True)
    files = {}
    for same, filename in [(True, "sites.csv"), (False, "title-holds.csv")]:
        subset = [r for r in survivors if r["title_agrees"] == same]
        if not subset:
            continue
        with (out / filename).open("x", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(subset[0]))
            w.writeheader()
            w.writerows(subset)
        files[filename] = {
            "hash": digest(out / filename),
            "rows": len(subset),
            "plans": len({r["plan_id"] for r in subset}),
            "pairs": len({(r["plan_id"], r["county"]) for r in subset}),
            "no_prior_service": len(
                {(r["plan_id"], r["county"]) for r in subset if not r["prior_services"]}
            ),
            "basket": len(
                {
                    (r["plan_id"], r["county"], r["code"])
                    for r in subset
                    if r["basket_unit"]
                }
            ),
        }
    manifest = {
        "checked": "2026-12-25",
        "snapshot": DAY,
        "directory_date": "2026-12-18",
        "inputs": inputs,
        "plans": plans,
        "sources": refs,
        "crosswalk": evidence,
        "directory_links": dict(Counter(pid[:7] for n, pid in hits)),
        "filtered": dict(issues),
        "files": files,
        "held_flat_amounts": flat,
        "before_name": [[*k, v] for k, v in price_sites.items()],
        "scope": "Individual On HIOS. 2026 negotiated inpatient MS-DRG institutional FFS, unmodified, no POS, expires 9999-12-31, 2027 PREFERRED exact plan, hospital NPI, street and county. November dated review. Withhold one amount repeated for all DRGs at any site and file. Hold Premier vs Enhanced and other title changes. No 2027 rates or patient costs. Existing base services may overlap.",
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    print(files, issues)


if __name__ == "__main__":
    run(Path("build/discovery-acnext-v2"))

"""Independent OH and TN Oscar individual panel tests, never direct prices."""

import csv
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.broad_roster import ROLES, wa
from scripts.discovery_centene_sites import zipareas
from scripts.discovery_fhcp import REGISTRY_SHA
from scripts.discovery_rates import digest, require
from scripts.discovery_sc import DATA, PUFS, records
from scripts.wa_storage import ROOT

DIR = Path("build/discovery-oscar")
RAW = ROOT / "raw/parity20"
INDEX = "59798SC-69d8ea48cbf01dd7"
ISSUER = "plan-96efab37396cbdec"
SCOPE = {
    "TN": (
        "23552TN002",
        "033",
        "Individual Tennessee",
        "611a48fd972f825f443c15a93f125ad9fbf6888331ee777ed3312277c4dc4f00",
        16353,
        19,
        62,
    ),
    "OH": (
        "29341OH010",
        "020",
        "Individual Ohio Columbus",
        "9f22d11cae76cd2d1d8bd784e4e605914bb39e7fef38b8eabb580f16251ad30f",
        7800,
        20,
        64,
    ),
}
CODES = {
    "99203",
    "99204",
    "99213",
    "99214",
    "99395",
    "97110",
    "90834",
    "90837",
    "90791",
    "11102",
    "17000",
    "98941",
    "93000",
    "92014",
    "20610",
}
RULES = {
    c: {r: tuple(ROLES[r]) for r, m, p in wa.rules("CPT", c) if not m and "11" in p}
    for c in CODES
}


FORMS = {
    "OH": (
        "OH.complete",
        "b7a1fb6083383ac8b302b1401e202b366874ad581821effa2e3a45922a5a33d7",
        "263ca31f7f5a3e792baf10c08b61a1611076b7cc",
        "b4a301c9b700b621aae7f05bb54bf885e75b2fe4bb0419668131a99b453aeaab",
    ),
    "TN": (
        "TN.html",
        "5eaa9aa069224e5195f68b315a56b55423ee8f8294cf2429018a73133f0375b3",
        "e1fa1fff27189216fe56b3e340349e0a1d2961fb",
        "9fa3e203d32f0fb940cfccaa06b637a69976d8eba49b72cffa5279e334bbe5a8",
    ),
}


def check_plan(row, st, forms, p):
    product, network, *_ = SCOPE[st]
    pid = row["PlanId"][:14]
    require(
        row["PlanId"] == pid + "-01"
        and row["HIOSProductId"] == pid[:10] == product
        and row["ServiceAreaId"] == st + "S001"
        and row["NetworkId"] == st + "N001"
        and row["QHPNonQHPTypeId"] == "Both"
        and row["PlanEffectiveDate"] == "2027-01-01"
        and row["PlanExpirationDate"] == "2027-12-31"
        and row["URLForSummaryofBenefitsCoverage"] in forms
        and p["marketing_name"] == row["PlanMarketingName"]
        and p["plan_id"] == pid
        and p["plan_id_type"] == "HIOS-PLAN-ID"
        and p["network"] == [{"network_tier": "PREFERRED"}]
        and 2027 in p["years"],
        "Identity conflict",
    )
    tiered = row["MultipleInNetworkTiers"]
    require(
        tiered in {"Yes", "No"}
        and (tiered == "No")
        == (pid[-4:] in {"0050", "0052", "0053"})
        == row["PlanMarketingName"].endswith("Classic Standard"),
        "Review tier",
    )
    return {
        "name": p["marketing_name"],
        "type": row["PlanType"],
        "tiered": tiered == "Yes",
        "network_tag": network,
        "sbc": row["URLForSummaryofBenefitsCoverage"],
    }


def bridge():
    sources = {k: DATA[k] for k in (ISSUER, INDEX, "oscar.html")}
    for k, v in sources.items():
        path = Path("build/discovery-va/oscar.html") if k == "oscar.html" else RAW / k
        require(digest(path) == v[1], "Changed issuer source")
    toc = json.loads((RAW / INDEX).read_bytes())
    require(toc["last_updated_on"] == "2026-12-01", "Changed TOC")
    people = json.loads((RAW / ISSUER).read_bytes())
    tables = {}
    for k, p in PUFS.items():
        require(digest(RAW / k) == p[1], "Changed federal source")
        tables[k] = [
            r
            for r in records(RAW / k)
            if r["IssuerId"] in {"29341", "23552"}
            and r["MarketCoverage"] == "Individual"
            and r["DentalOnlyPlan"] == "No"
            and r["BusinessYear"] == "2027"
        ]
    review = {}
    for st, (product, tag, label, sha, _, n, ncounty) in SCOPE.items():
        fn, h, grid, gh = FORMS[st]
        require(
            digest(DIR / fn) == h
            and digest(DIR / (st + ".pdf")) == gh
            and grid in Path("build/discovery-va/oscar.html").read_text(),
            "Source revision",
        )
        forms = (DIR / fn).read_text()
        urls = []
        for group in toc["reporting_structure"]:
            for plan in group["reporting_plans"]:
                if plan["plan_id"] != product or not group.get("in_network_files"):
                    continue
                require(
                    plan["plan_id_type"] == "hios"
                    and plan["plan_market_type"] == "individual"
                    and plan["plan_name"] == label,
                    "Different medical product",
                )
                urls.extend(
                    x["location"]
                    for x in group["in_network_files"]
                    if x["description"] == "Oscar Health Insurance"
                )
        (url,) = urls
        require(url.endswith(f"/20261201-oscar-{tag}-in-network.json"), "Medical tag")
        (network,) = [r for r in tables["network-puf.zip"] if r["StateCode"] == st]
        require(
            network["NetworkId"] == st + "N001"
            and network["NetworkURL"]
            == f"https://www.hioscar.com/search/?networkId={tag}&year=2027",
            "Panel URL",
        )
        counties = []
        for r in tables["service-area-puf.zip"]:
            if r["StateCode"] != st:
                continue
            require(
                r["ServiceAreaId"] == st + "S001"
                and r["PartialCounty"] == "No"
                and not r["ZipCodes"],
                "ZIP scope",
            )
            counties.append(r["County"])
        issuer = {
            p["plan_id"]: p
            for p in people
            if p["plan_id"].startswith(product) and 2027 in p["years"]
        }
        plans = {}
        for r in tables["plan-attributes-puf.zip"]:
            if r["StateCode"] != st or not r["PlanId"].endswith("-01"):
                continue
            pid = r["PlanId"][:14]
            require(pid not in plans, "Duplicate plan")
            plans[pid] = check_plan(r, st, forms, issuer[pid])
        require(
            plans.keys() == issuer.keys()
            and len(plans) == n
            and len(set(counties)) == len(counties) == ncounty,
            "Changed roster",
        )
        review[st] = {
            "plans": plans,
            "county": sorted(counties),
            "network": network,
            "product": product,
            "disclosure": url,
            "sha256": sha,
            "label": label,
            "forms": [f"https://www.hioscar.com/forms/2027/{st.lower()}", h],
            "grid": [
                f"https://cdn.sanity.io/files/jnbz686p/hioscar_production/{grid}.pdf",
                gh,
            ],
        }
    return {"reviewed": "2026-12-25", "sources": {**PUFS, **sources}, "states": review}


def valid(p):
    return (
        p["billing_class"] == "professional"
        and p["setting"] in {"outpatient", "both"}
        and "11" in p.get("service_code", [])
        and all(re.fullmatch(r"\d\d", v) for v in p["service_code"])
        and not p.get("billing_code_modifier")
        and not p.get("additional_information")
        and p["negotiated_type"] == "negotiated"
        and p["expiration_date"] > "2027-01-01"
        and p["negotiated_rate"] >= 0.2
        and int(p["negotiated_rate"] * 100) == p["negotiated_rate"] * 100
    )


def scan(st):
    _, _, label, sha, count, _, _ = SCOPE[st]
    source = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    with zstd.open(source, "rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == sha, "Schedule")
    offers = defaultdict(set)
    counts = Counter()
    with zstd.open(source, "rb") as f:
        for item in ijson.items(f, "in_network.item"):
            code = item["billing_code"]
            if (
                item["billing_code_type"] != "HCPCS"
                or code not in CODES
                or item["negotiation_arrangement"] != "ffs"
                or item.get("bundled_codes")
                or item.get("covered_services")
            ):
                continue
            for rec in item["negotiated_rates"]:
                for p in rec["negotiated_prices"]:
                    if valid(p):
                        scope = (
                            code,
                            int(p["negotiated_rate"] * 100),
                            p["expiration_date"],
                            p["setting"],
                            ",".join(p["service_code"]),
                        )
                        counts["accepted_terms"] += 1
                        for gid in rec["provider_references"]:
                            offers[gid].add(scope)
    seen = set()
    groups = {}
    with zstd.open(source, "rb") as f:
        for entry in ijson.items(f, "provider_references.item"):
            gid = entry["provider_group_id"]
            require(gid not in seen and entry["network_name"] == [label], "Group scope")
            seen.add(gid)
            if gid not in offers:
                continue
            (pay,) = entry["provider_groups"]
            tin = pay["tin"]
            if (
                tin["type"] == "ein"
                and re.fullmatch(r"\d{2}-?\d{7}", tin["value"])
                and tin.get("business_name", "").strip()
            ):
                groups[gid] = (
                    tin["value"].replace("-", ""),
                    tin["business_name"].strip(),
                    set(map(str, pay["npi"])),
                )
    require(len(seen) == count and offers.keys() <= seen, "Missing references")
    counts["named_groups"] = len(groups)
    del seen
    return offers, groups, counts


def candidates(st, registry, areas, gaps):
    offers, groups, counts = scan(st)
    reg = registry()
    names = defaultdict(set)
    compatible = set()
    bills = defaultdict(set)
    people = defaultdict(set)
    for gid, (bill, name, npis) in groups.items():
        names[bill].add(name)
        for scope in offers[gid]:
            bills[bill, scope[0]].add(scope)
        for npi in npis:
            if npi not in reg:
                continue
            county, postal, tax = reg[npi]
            for scope in offers[gid]:
                code = scope[0]
                people[npi, code].add((bill, scope))
                for role, prefix in RULES[code].items():
                    if any(s.startswith(prefix) for s in tax.split()):
                        compatible.add((bill, npi, role, county, postal, gid, scope))
    counts["compatible"] = len(compatible)
    targets = set()
    resolved = defaultdict(set)
    aliases = {v: i for i, v in enumerate(sorted(names), 1)}
    evidence = []
    for bill, npi, role, county, postal, gid, scope in compatible:
        code = scope[0]
        if (
            len(names[bill]) != 1
            or len(bills[bill, code]) != 1
            or len(people[npi, code]) != 1
        ):
            continue
        counts["unique"] += 1
        if not county:
            if set(areas.get(postal, ())) & gaps:
                targets.add((st, npi, postal))
                evidence.append(
                    [
                        npi,
                        postal,
                        role,
                        gid,
                        aliases[bill],
                        next(iter(names[bill])),
                        *scope,
                    ]
                )
        else:
            resolved[county, code, role].add(bill)
    with (DIR / (st + "_evidence.csv")).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "npi",
                "postal",
                "role",
                "group_id",
                "billing_key",
                "business",
                "code",
                "cents",
                "expires",
                "setting",
                "places",
            ]
        )
        w.writerows(sorted(evidence))
    return targets, resolved, counts


def run():
    os.umask(0o077)
    path = ROOT / "staging/national-providers-20261220/registry.parquet"
    require(digest(path) == REGISTRY_SHA, "Registry")
    db = sqlite3.connect(
        f"file:{ROOT}/reports/national-discovery/inventory.sqlite?mode=ro&immutable=1",
        uri=True,
    )
    areas = zipareas()
    results = bridge()
    results["restricted"] = (
        "Historical 2026-12-01 product only. Professional FFS negotiated numeric HCPCS, no modifiers, POS 11 in multi-place list. Explicit tier assignment missing. No 2027 service price or split ZIP county claim."
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "40MB", "temp_directory": ""}
    ) as d:
        for st, (product, *_) in SCOPE.items():

            def registry(st=st):
                return {
                    n: (county, postal, tax)
                    for n, county, postal, tax in d.execute(
                        """select npi,county,postal,tax from read_parquet(?) where kind='1' and state=? and tax is not null and regexp_matches(tax,'(^| )(20|36|17|10|22|15|11|25|26)')""",
                        [str(path), st],
                    ).fetchall()
                }

            gaps = {
                row[0]
                for row in db.execute(
                    "select distinct county from current_basket where issuer=? and current_services=0",
                    [product[:5]],
                )
            }
            targets, resolved, counts = candidates(st, registry, areas, gaps)
            print(
                st,
                counts,
                len(targets),
                len(resolved),
                len({k[0] for k in resolved} & gaps),
                flush=True,
            )
            out = DIR / (st + "_targets.csv")
            with out.open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["state", "npi", "postal"])
                w.writerows(sorted(targets))
            out.chmod(0o600)
            results["states"][st].update(
                {
                    "counts": counts,
                    "gaps": sorted(gaps),
                    "targets": len(targets),
                    "target_hash": digest(out),
                    "evidence_hash": digest(DIR / (st + "_evidence.csv")),
                    "named_billers": {
                        " ".join(k): len(v) for k, v in sorted(resolved.items())
                    },
                }
            )

    db.close()
    return results


if __name__ == "__main__":
    (DIR / "terms.json").write_text(json.dumps(run(), sort_keys=True, indent=2) + "\n")

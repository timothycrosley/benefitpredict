"""NY UHC Compass. Require an individual QHP inpatient link and a typed local price."""

import argparse
import csv
import gzip
import json
import re
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import ADMIT, CROSSWALK, REG, REPORT, ROOT, aliases, legal
from scripts.national_address import street_keys

PRODUCT = "54235NY001"
SHA = "475d3f277cdffab1f7a4e94e88a15cda783ab2a80b6f857f12808c2a7a822a6a"
INDEX = "https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/2026-12-01/2026-12-01_UnitedHealthcare-of-New-York-Inc_index.json"
GUIDE = "https://ams-gateway.uhcprovider.com/content/dam/provider/docs/public/health-plans/exchanges/guides/NY-Exchange-2027-QRG.pdf"
NETWORK = "New-York-Provider-Network"
DIR_ARCHIVE = "ba5870c2d8e8fa8524cb1a91c233dafc249b03c8a34dff585542ea13f5a16ef7"
NY = ROOT / "staging/national-coverage/ny2027-49ij50i7"
PNDS = ROOT / "normalized/national-coverage/pnds" / DIR_ARCHIVE
SITE = {
    6: ("1013998426", "11714", "36059", "330332", "ST. JOSEPH HOSPITAL"),
    260: (
        "1043279565",
        "11576",
        "36059",
        "330182",
        "ST. FRANCIS HOSPITAL & HEART CENTER",
    ),
    821: ("1508845322", "11743", "36103", "330045", "HUNTINGTON HOSPITAL"),
}
LOCAL = {
    "index.json": "d5119e9057970bc200092518a4b885e36a4f4314887bb7cc405c564cf718af79",
    "qrg.pdf": "044bf24eb12b7a047076396662fd65468595acb8b1d51bc6b79c4503761c1799",
    "11576.json": "09d298f1ec0ddefd8ce3d84df91a41fc36e676570643d2ede1dd2d97c2e76f3e",
    "11714.json": "0ee13521e120be21c77b310839ad4cfe8f7ed460c1337a6a49035242f10a006c",
    "11743.json": "ed29d1d09759b6d6c085bbe59d50b422d9aabb475fa4e58c5d29c0cdaad76db7",
}


def check_site(record, expected, city, street):
    npi, postal, county, ccn, name = expected
    issuer, facility, address, town = record["location"]
    require(
        issuer.startswith("UnitedHealthcare of New York Inc. (")
        and facility == name
        and record["county"] == {"36059": "Nassau", "36103": "Suffolk"}[county]
        and record["zip"] == postal
        and town == f"{city}, NY {postal}"
        and set(street_keys(address)).intersection(street_keys(street))
        and record["reported"]
        == "United Healthcare - Individual Marketplace QHP data submitted on Dec 07, 2026"
        and record["refreshed"] == "12/17/2026"
        and record["service"] == "Hospital Inpatient",
        "Review current directory facility, product and service",
    )
    return {
        "npi": npi,
        "postal": postal,
        "county": county,
        "ccn": ccn,
        "city": city,
        "street": street,
        "facility": name,
        "observed": "2026-12-07",
        "service": "Hospital Inpatient",
    }


def check_plan(p):
    require(
        p["plan_id"].startswith(PRODUCT)
        and p["pnds"] == "0149"
        and p["indicator"] == 1
        and p["company_network"] == "NYN001/UHC Compass"
        and p["serff"] == "UHLC-134947070"
        and p["issuer"] == "UnitedHealthcare",
        "DFS exhibit keys",
    )
    return not p["child_only"]


def check_toc(index, source):
    require(
        index["reporting_entity_name"] == "UnitedHealthcare-of-New-York-Inc"
        and index["reporting_entity_type"] == "Insurer"
        and index["last_updated_on"] == "2027-01-01"
        and index["version"] == "2.0.0",
        "TOC scope",
    )
    (row,) = [
        s
        for s in index["reporting_structure"]
        if any(
            p["plan_id"] == PRODUCT and p["plan_name"] == NETWORK
            for p in s["reporting_plans"]
        )
    ]
    (plan,) = row["reporting_plans"]
    require(
        plan["issuer_name"] == index["reporting_entity_name"]
        and plan["plan_id_type"] == "HIOS"
        and plan["plan_market_type"] == "individual"
        and [v["location"] for v in row["in_network_files"]] == [source]
        and source.endswith("_NYNETWORKEXGN_in-network-rates.json.gz"),
        "Network role",
    )


def price_check(item, ref, price):
    if price["negotiated_type"] == "per diem":
        return "per diem"
    require(
        item["negotiation_arrangement"] == "ffs"
        and not item["severity_of_illness"]
        and not item.get("bundled_codes")
        and not item.get("covered_services")
        and re.fullmatch(r"0?\d{3}", item["billing_code"])
        and len(ref["provider_references"]) == len(ref["negotiated_prices"]) == 1
        and price["setting"] == "inpatient"
        and price["billing_class"] == "institutional"
        and price["negotiated_type"] == "negotiated"
        and not price["service_code"]
        and not price["billing_code_modifier"]
        and not price["additional_information"]
        and price["expiration_date"] == "9999-12-31",
        "Unexpected admission term",
    )
    rate = price["negotiated_rate"]
    if not 1 <= rate <= 250000:
        return "outside limit"
    require(rate * 100 == int(rate * 100), "Sub-cent rate")
    return "candidate"


def panel(rows):
    schedules = defaultdict(set)
    for (gid, code), (price, _) in rows.items():
        schedules[gid].add((code, price))
    nonflat = {k: v for k, v in schedules.items() if len({p for _, p in v}) > 1}
    return {
        k: sorted(other for other, s in nonflat.items() if v == s and other != k)
        for k, v in nonflat.items()
    }


def terms(path):
    found = {}
    labels = {}
    issues = Counter()
    with gzip.open(path, "rb") as stream:
        prefix = b"".join(next(stream) for _ in range(7))
        header = json.loads(prefix.rstrip(b",\r\n ") + b"}")
        require(
            header["reporting_entity_name"] == "UnitedHealthcare of New York Inc."
            and header["last_updated_on"] == "2026-12-01"
            and header["version"] == "2.0.0"
            and next(stream).strip() == b'"in_network": [',
            "Header drift",
        )
        for g in header["provider_references"]:
            k = g["provider_group_id"]
            if k not in SITE:
                continue
            (group,) = g["provider_groups"]
            tin = group["tin"]
            require(
                k not in labels
                and g["network_name"] == [NETWORK]
                and group["npi"] == [SITE[k][0]]
                and tin["type"] == "ein"
                and re.fullmatch(r"\d{9}", tin["value"]),
                "Billing identity",
            )
            labels[k] = tin["business_name"], tin["value"]
        require(labels.keys() == SITE.keys(), "Missing provider group")
        for line in stream:
            if b'"billing_code_type":"MS-DRG"' not in line:
                continue
            item = json.loads(line.strip().rstrip(b","), parse_float=Decimal)
            for ref in item["negotiated_rates"]:
                for k in set(ref["provider_references"]) & SITE.keys():
                    key = k, "MS-DRG-" + item["billing_code"][-3:]
                    for p in ref["negotiated_prices"]:
                        check = price_check(item, ref, p)
                        issues[check] += 1
                        require(key not in found, "Overlapping DRG")
                        found[key] = (
                            (int(p["negotiated_rate"] * 100), p["expiration_date"])
                            if check == "candidate"
                            else None
                        )
    return labels, {k: v for k, v in found.items() if v}, dict(issues)


def verify(db, docs, paths, inputs, labels, raw):
    for name in (
        "registry",
        "geography",
        "pnds",
        "basket",
        "screen",
        "providers",
        "rate_providers",
        "rates",
        "prior",
    ):
        db.read_parquet(str(paths[name])).create_view(name)
    hdr = json.loads(paths["filings"].read_bytes())
    ids = [p for p in hdr if p["plan_id"].startswith(PRODUCT)]
    plans = {p["plan_id"]: p for p in ids if check_plan(p)}
    require(len(plans) == 11 and len(ids) == 16, "Review adult or child-only scope")
    offers = db.execute(
        "select plan_id,county from prior where year=2027 and starts_with(plan_id,?) and county in ('36059','36103')",
        [PRODUCT],
    ).fetchall()
    require(
        sorted(offers) == sorted((p, c) for p in plans for c in ("36059", "36103")),
        "Check prior offerings",
    )
    alt = aliases({v[0] for v in SITE.values()}, inputs)
    sites = {}
    for gid, expected in SITE.items():
        npi, postal, county, ccn, _ = expected
        name, tin = labels[gid]
        ((city, street, org),) = db.execute(
            """select distinct h.city,h.street,r.organization from geography h
            join registry r using(npi,state,postal,city) join pnds d on h.npi=d.npi and h.county=d.county and h.postal=d.postal
            where h.npi=? and h.county=? and h.postal=? and h.ccn=? and h.state='NY'
            and (r.county is null or r.county=h.county) and r.kind='2' and contains(r.tax,'282N')
            and d.pnds='0149' and d.indicator='1'""",
            [npi, county, postal, ccn],
        ).fetchall()
        distinct = db.execute(
            "select distinct provider_group_id,npi,tin,business_name from providers where npi=? or provider_group_id=?",
            [npi, gid],
        ).fetchall()
        require(
            distinct == [(gid, npi, tin, name)],
            "Competing billing group or legal label",
        )
        proof = check_site(
            json.loads((docs / (postal + ".json")).read_bytes()), expected, city, street
        )
        if legal(name) == legal(org):
            identity = "NPPES legal name"
        else:
            require(
                gid == 6
                and legal(name) == legal(proof["facility"])
                and any(legal(n) == legal(name) for n, _ in alt[npi]),
                "Unsupported billing alias",
            )
            identity = "NPPES other name and live QHP location"
        sites[gid] = {
            **proof,
            "organization": org,
            "business_name": name,
            "identity": identity,
        }
    typed = db.execute("""select distinct provider_group_id,'MS-DRG-'||right(billing_code,3),round(negotiated_rate*100)::int,expiration_date
        from rates join rate_providers using(rate_group_id)
        where provider_group_id in (6,260,821) and billing_code_type='MS-DRG'
          and billing_class='institutional' and setting='inpatient' and modifiers='' and service_codes=''
          and negotiation_arrangement='ffs' and negotiated_type='negotiated'
          and negotiated_rate between 1 and 250000 and try_cast(expiration_date as date)>=date '2026-12-25'""").fetchall()
    require(
        sorted(typed) == sorted((*k, *v) for k, v in raw.items()),
        "Typed admission discrepancy",
    )
    screened = set(
        db.execute(
            """select distinct npis[1],county,code,cents from screen where len(npis)=1 and state='NY'
        and sha=? and network=? and basis='negotiated' and setting='inpatient' and billing_class='institutional' and snapshot='2026-12-01'""",
            [SHA, NETWORK],
        ).fetchall()
    )
    basket = {r[0] for r in db.execute("select distinct code from basket").fetchall()}
    shared = panel(raw)
    require(set(shared) == SITE.keys(), "Flat or missing schedule")
    result = []
    for (gid, code), (cents, expires) in sorted(raw.items()):
        s = sites[gid]
        require(
            (s["npi"], s["county"], code, cents) in screened, "Prior amount mismatch"
        )
        for pid, c in sorted(offers):
            if c == s["county"]:
                result.append(
                    {
                        "plan_id": pid,
                        **s,
                        "product": PRODUCT,
                        "group_id": gid,
                        "code": code,
                        "cents": cents,
                        "expiration_date": expires,
                        "basket_unit": code in basket,
                        "same_schedule": " ".join(map(str, shared[gid])),
                        "scope": "inpatient product inference only",
                    }
                )
    return result, shared


def run(docs, out):
    src = ADMIT / SHA
    paths = {
        "registry": REG,
        "geography": CROSSWALK / "matches.parquet",
        "proof": CROSSWALK / "evidence.json",
        "basket": ROOT / "reports/basket-x3jpwbok/basket.parquet",
        "pnds": PNDS / "Ancillary.parquet",
        "receipt": PNDS / "Ancillary.json",
        "state": NY / "audit.json",
        "filings": NY / "plans.json",
        "prior": ROOT / "staging/broad-20261223/release/NY/plans.parquet",
        "raw": ROOT / "archive/blobs/47" / (SHA + ".gz"),
        "screen": REPORT / "hospitals" / (SHA + ".parquet"),
        "audit": src / "audit.json",
        **{k: src / (k + ".parquet") for k in ("providers", "rates", "rate_providers")},
    }
    inputs = {str(p): digest(p) for p in [*paths.values(), *(docs / k for k in LOCAL)]}
    require(
        all(inputs[str(docs / k)] == h for k, h in LOCAL.items()),
        "Review refreshed NY data",
    )
    checks = json.loads(paths["proof"].read_bytes())
    receipt = json.loads(paths["receipt"].read_bytes())
    source = json.loads(paths["audit"].read_bytes())
    require(
        inputs[str(paths["registry"])] == checks["registry"]
        and inputs[str(paths["geography"])] == checks["sha256"]
        and receipt["archive"] == DIR_ARCHIVE
        and receipt["quarter"] == "Quarter 2 2026"
        and inputs[str(paths["pnds"])] == receipt["sha256"]
        and inputs[str(paths["filings"])]
        == "aafa6af6de40200038e1ed123760025d1a24085b38d4147b2455770f6446b68d",
        "Geography or filing drift",
    )
    require(
        source["network"] == NETWORK
        and source["digest"] == inputs[str(paths["raw"])] == SHA
        and all(
            inputs[str(paths[k])] == source["hashes"][paths[k].name]
            for k in ("rates", "providers", "rate_providers")
        ),
        "Source drift",
    )
    check_toc(json.loads((docs / "index.json").read_bytes()), source["source"])
    guide = " ".join(
        subprocess.check_output(
            ["pdftotext", "-layout", "-f", "1", "-l", "1", docs / "qrg.pdf", "-"],
            text=True,
        ).split()
    )
    require(
        "2027 UnitedHealthcare Individual Exchange plans New York" in guide
        and "These plans use the Compass network" in guide,
        "Provider guide",
    )
    labels, raw, excluded = terms(paths["raw"])
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "90MB", "temp_directory": ""}
    ) as db:
        rows, shared = verify(db, docs, paths, inputs, labels, raw)
    require(
        len({(r["npi"], r["county"], r["plan_id"], r["code"]) for r in rows})
        == len(rows),
        "Duplicate unit",
    )
    out.mkdir(parents=True, exist_ok=False)
    path = out / "opportunities.csv"
    with path.open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    counts = {
        k: len({tuple(r[c] for c in k.split()) for r in rows})
        for k in ("plan_id", "npi", "plan_id county", "plan_id county code")
    }
    counts["basket_units"] = len(
        {(r["plan_id"], r["county"], r["code"]) for r in rows if r["basket_unit"]}
    )
    dfs = {
        k: v
        for k, v in json.loads(paths["state"].read_bytes())["sources"].items()
        if "UHLC-134947070" in k
    }
    report = {
        "checked": "2026-12-25",
        "product": PRODUCT,
        "state": "NY",
        "issuer": "54235",
        "year": 2027,
        "network": "NYN001/UHC Compass",
        "pnds": "0149",
        "indicator": 1,
        "index": INDEX,
        "index_label": "2027-01-01",
        "rates": source,
        "rate_date": "2026-12-01",
        "guide": GUIDE,
        "dfs": dfs,
        "q2_directory": receipt,
        "directory": "https://pndslookup.health.ny.gov/",
        "submitted": "2026-12-07",
        "refreshed": "2026-12-17",
        "inputs": inputs,
        "reviewed_terms": excluded,
        "identical_schedules": shared,
        "counts": counts,
        "rows": len(rows),
        "sha256": digest(path),
        "limits": "December in-market admission observations are product-level only. Search results have no plan year or NPI. Use the historical PNDS identifier and exact CMS site address together. Exclude 5 child-only plans. Groups 6 and 260 share the entire schedule, 16 DRGs at three price points. Do not count shared schedules twice as independent quotes. One amount above the acceptance limit and all per diems excluded.",
    }
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(counts, excluded, len(rows), digest(path), digest(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=Path("build/discovery-uhcny"))
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))

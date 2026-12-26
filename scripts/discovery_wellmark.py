"""Wellmark Iowa. Separate HMO and UnityPoint provider groups within one HIOS product."""

import argparse
import csv
import gzip
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_rates import digest, require

PRODUCT = "25896IA037"
DAY = "2026-12-01"
INDEX = "9620183cb855635037f16d7c6144e7383841ace7425fe9aef60efcc877bdc77e"
URL = "https://mrf.healthsparq.com/wmrk-egress.nophi.kyruushsq.com/prd/mrf/WMRK_I/WELLMARK/2026-12-01/"
TOC = URL + "tableOfContents/2026-12-01_WELLMARK_index.json.gz"
PUF = {
    "network": "974acf182f959439f335d747ebcf5c4ca1530c332eab44a932b619b1aeba20fc",
    "plan-attributes": "25bee7b3122ebf9fb49c3b4eee6fbbf65e9c099785c4e019477ab71b363bdcd9",
    "service-area": "c192a6df3c6d4993e09061e761c890b08811f357981c53db9fdb6d4d43b5ca6a",
}
NETWORKS = {
    "IAN001": {
        "catalog": "Wellmark Health Plan of Iowa",
        "header": "HMO Wellmark Health Plan of Iowa",
        "area": "IAS001",
        "tag": "WMKIA",
        "outline": "https://digital-assets.wellmark.com/adobe/assets/urn:aaid:aem:c6592fc3-013c-4550-8b3d-dabdbb4353c8/original/as/m9319149-py27-ooc-wellmark-blue-hmo-A.pdf",
        "file": "hmo.pdf",
        "sha256": "86ddd896450f63a77abd992f0da0f3862da6e88c771ae28e120eb00f7aa9caac",
        "price_url": URL
        + "inNetworkRates/2026-12-01_WMK_I_PLAN1_13A0_Wellmark.json.gz",
        "price_sha256": "27d8ce4f812bf610d952eabcff899709a611134bd9d6c841afe1de5631b5e0ab",
    },
    "IAN002": {
        "catalog": "Welmark Health Plan of Iowa - UPH",
        "header": "Wellmark Blue HMO I UnityPoint Health",
        "area": "IAS002",
        "tag": "WMKUPH",
        "outline": "https://digital-assets.wellmark.com/adobe/assets/urn:aaid:aem:2ab98957-83e9-4eae-8797-821016e03dbb/original/as/m3822019-py27-ooc-wellmark-blue-hmo-unitypoint-health-A.pdf",
        "file": "uph.pdf",
        "sha256": "864f4ff76f12b2a7ae1821f96461d378241e1574d9307f171308fc60c4260374",
        "price_url": URL
        + "inNetworkRates/2026-12-01_WMK_I_PLAN9_13A0_Wellmark.json.gz",
        "price_sha256": "a18d89d795d5077f7bbe453a55dc2d42f706b7692e277cda31739e540314a768",
    },
}
REG = "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a"


def records(root, key):
    p = root / "raw/parity20" / (key + "-puf.zip")
    require(digest(p) == PUF[key], "Review revised CMS data")
    with (
        ZipFile(p) as z,
        io.TextIOWrapper(z.open(key + "-puf.csv"), encoding="utf-8-sig") as f,
    ):
        for row in csv.DictReader(f):
            if (row["IssuerId"], row["MarketCoverage"], row["DentalOnlyPlan"]) == (
                "25896",
                "Individual",
                "No",
            ):
                require(
                    row["BusinessYear"] == "2027" and row["StateCode"] == "IA",
                    "Market mismatch",
                )
                yield row


def catalog(root, site, docs, inputs):
    path = site / "data/IA.json"
    inputs[str(path)] = digest(path)
    counties = json.loads(path.read_bytes())
    network = {r["NetworkId"]: r["NetworkName"] for r in records(root, "network")}
    require(
        network == {k: v["catalog"] for k, v in NETWORKS.items()}, "Unexpected network"
    )
    areas = defaultdict(set)
    for row in records(root, "service-area"):
        area = row["ServiceAreaId"]
        if row["CoverEntireState"] == "Yes":
            require(
                area == "IAS001" and not row["County"] and not areas[area],
                "Review statewide listing",
            )
            areas[area].update(counties)
        else:
            require(
                area == "IAS002"
                and row["PartialCounty"] == "No"
                and not row["ZipCodes"]
                and row["County"] in counties
                and row["County"] not in areas[area],
                "Review county",
            )
            areas[area].add(row["County"])
    require(len(areas["IAS001"]) == 99 and len(areas["IAS002"]) == 23, "Review areas")
    offers = {}
    for row in records(root, "plan-attributes"):
        if not row["PlanId"].endswith("-01"):
            continue
        pid = row["StandardComponentId"]
        net = row["NetworkId"]
        ref = NETWORKS[net]
        require(
            row["PlanId"] == pid + "-01"
            and pid[:10] == row["HIOSProductId"] == PRODUCT
            and row["QHPNonQHPTypeId"] == "Both"
            and row["PlanType"] == "HMO"
            and row["PlanBrochure"] == ref["outline"]
            and row["ServiceAreaId"] == ref["area"]
            and ("UnityPoint" in row["PlanMarketingName"]) == (net == "IAN002"),
            "Plan mismatch",
        )
        for c in areas[ref["area"]]:
            require((pid, c) not in offers, "Ambiguous plan")
            offers[pid, c] = (net, row["PlanMarketingName"])
    for net, ref in NETWORKS.items():
        path = docs / ref["file"]
        require(digest(path) == ref["sha256"], "Review new outline")
        cover = " ".join(
            subprocess.check_output(
                ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
            ).split()
        )
        require(
            "Wellmark Blue HMO" in cover
            and "Outline of coverage for individual and family ACA plans" in cover
            and ("UnityPoint Health" in cover) == (net == "IAN002"),
            "Issuer outline changed",
        )
    local = {}
    for c, (_, _, file) in counties.items():
        p = site / "data/IA" / (file + ".json")
        inputs[str(p)] = digest(p)
        data = json.loads(p.read_bytes())
        for row in data["plans"]:
            pid = row["id"]
            if not pid.startswith(PRODUCT):
                continue
            net, name = offers[pid, c]
            require(
                data["year"] == 2027
                and row["network"] == network[net]
                and row["name"] == name
                and row["type"] == "HMO"
                and row["links"]["Plan brochure"] == NETWORKS[net]["outline"],
                "Catalog discrepancy",
            )
            local[pid, c] = net
    require(
        local.keys() == offers.keys() and len(local) == 762, "Missing county listings"
    )
    return local


def blob(root, h):
    p = root / "archive/blobs" / h[:2] / (h + ".gz")
    require(digest(p) == h, "Retained archive changed")
    return p


def index(root):
    source = blob(root, INDEX)
    with gzip.open(source) as f:
        data = json.load(f)
    require(
        data["last_updated_on"] == DAY and data["reporting_entity_name"] == "Wellmark",
        "Index vintage",
    )
    hits = Counter()
    for row in data["reporting_structure"]:
        for p in row["reporting_plans"]:
            if p["plan_id"] != PRODUCT:
                continue
            require(
                p["issuer_name"] == "WELLMARK"
                and p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "hios",
                "Issuer mismatch",
            )
            (link,) = row["in_network_files"]
            hits[link["location"]] += 1
    require(
        hits
        == {NETWORKS["IAN001"]["price_url"]: 30, NETWORKS["IAN002"]["price_url"]: 13},
        "Product archives changed",
    )
    return hits


def price_site(ref, plans, c, site, inputs):
    p = site / "prices/networks" / (c + ".json")
    if not p.exists():
        return None
    inputs[str(p)] = digest(p)
    rows = [r for r in json.loads(p.read_bytes()) if r.get("schedule") == ref["tag"]]
    if not rows:
        return None
    (row,) = rows
    require(
        row["index"] == TOC
        and row["source"] == ref["price_url"]
        and row["date"] == DAY
        and row["networkName"] == ref["header"]
        and row["requiredNetwork"] == ref["catalog"]
        and row["issuerNetwork"]
        and set(row["plans"]) == plans
        and row["prices"] == row["related"],
        "Historical schedule mismatch",
    )
    return row


def places(code, service):
    if code.endswith("-UC"):
        return "20" in service or service == ["CSTM-00"]
    if code in {"43235", "43239", "45380", "45385"}:
        return "11" not in service and bool(set(service) & {"22", "24"})
    return "11" in service


def rates(root, ref, needed, stats):
    """Check approved provider labels, dates, billing class, setting and service location."""
    path = blob(root, ref["price_sha256"])
    with gzip.open(path) as f:
        header = f.read(195)
        require(
            b'"reporting_entity_name": "Wellmark"' in header
            and ('"last_updated_on":"' + DAY + '"').encode() in header,
            "Rate date",
        )
    allowed = set()
    with gzip.open(path) as f:
        for g in ijson.items(f, "provider_references.item"):
            if g["network_name"] == [ref["header"]]:
                gid = g["provider_group_id"]
                require(gid not in allowed, "Ambiguous reference")
                allowed.add(gid)
            else:
                stats["excluded_groups"] += 1
    stats["included_groups"] = len(allowed)
    selected = defaultdict(set)
    for code in needed:
        selected[code.removesuffix("-UC")].add(code)
    rows = set()
    with gzip.open(path) as f:
        for item in ijson.items(f, "in_network.item"):
            if (
                item["billing_code_type"] != "CPT"
                or item["billing_code"] not in selected
                or item["negotiation_arrangement"] != "ffs"
            ):
                continue
            for unit in item["negotiated_rates"]:
                groups = set(unit["provider_references"]) & allowed
                for p in unit["negotiated_prices"]:
                    if not (
                        p["setting"] == "both"
                        and p["billing_class"] == "professional"
                        and p["negotiated_type"] in {"fee schedule", "negotiated"}
                        and p["expiration_date"] >= "2026-12-25"
                        and not p.get("billing_code_modifier")
                        and 1 <= p["negotiated_rate"] <= 10000
                    ):
                        continue
                    for code in selected[item["billing_code"]]:
                        if places(code, p["service_code"]):
                            rows.update(
                                (
                                    g,
                                    code,
                                    p["negotiated_type"],
                                    round(p["negotiated_rate"] * 100),
                                )
                                for g in groups
                            )
    require(rows, "No matching professional rates")
    return rows


def amounts(db, root, h, rows, registry, inputs):
    base = root / "normalized/national-20261220" / h
    for name in ("rates", "providers", "rate_providers"):
        path = base / (name + ".parquet")
        inputs[str(path)] = digest(path)
        db.read_parquet(str(path)).create_view(name)
    db.execute(
        "create temp table selected(gid bigint, code varchar, basis varchar, cents bigint)"
    )
    db.executemany("insert into selected values(?,?,?,?)", list(rows))
    n = db.execute("""select count(*) from selected s semi join (
        select provider_group_id as gid,billing_code,negotiated_type as basis,round(negotiated_rate*100)::bigint as cents
        from rates join rate_providers using(rate_group_id) where billing_class='professional'
        and modifiers='' and billing_code in (select distinct code[:5] from selected)) r
        on s.gid=r.gid and s.code[:5]=r.billing_code and s.basis=r.basis and s.cents=r.cents""").fetchone()[
        0
    ]
    require(n == len(rows), "Group rate missing from retained records")
    db.execute("""create temp table pins as select distinct npi,provider_group_id as gid from providers
        semi join selected on provider_group_id=gid where regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')""")
    db.read_parquet(str(registry)).create_view("registry")
    return set(
        db.execute("""with counties as (select distinct gid,county from registry join pins using(npi)
        where state='IA' and county is not null)
        select distinct county,code,basis,cents from counties join selected using(gid)""").fetchall()
    )


def run(root, site, docs, out):
    registry = root / "staging/national-providers-20261220/registry.parquet"
    require(digest(registry) == REG, "Provider registry changed")
    inputs = {str(registry): REG}
    offers = catalog(root, site, docs, inputs)
    hits = index(root)
    result = []
    summaries = defaultdict(Counter)
    for net, ref in NETWORKS.items():
        stats = summaries[net]
        ids = defaultdict(set)
        for (pid, c), k in offers.items():
            if k == net:
                ids[c].add(pid)
        schedules = {
            c: r
            for c, pids in ids.items()
            if (r := price_site(ref, pids, c, site, inputs))
        }
        needed = {k for r in schedules.values() for k in r["prices"]}
        rows = rates(root, ref, needed, stats)
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "135MB",
                "temp_directory": "",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": "false",
            }
        ) as db:
            observed = amounts(db, root, ref["price_sha256"], rows, registry, inputs)
        stats["matched_group_prices"] = len(rows)
        stats["index_entries"] = hits[ref["price_url"]]
        for county, pids in sorted(ids.items()):
            r = schedules.get(county, {})
            codes = defaultdict(list)
            for code, values in r.get("prices", {}).items():
                basis = (
                    "fee schedule" if code in r.get("feeCodes", []) else "negotiated"
                )
                require(values[1] > 0 and 0 < values[2] <= values[3], "Invalid summary")
                stats[basis + " site cells"] += 1
                if all(
                    (county, code, basis, round(v * 100)) in observed
                    for v in values[2:4]
                ):
                    codes[basis].append(code)
                    stats[basis + " matched cells"] += 1
                else:
                    stats["unconfirmed cells"] += 1
            if codes:
                stats["matched counties"] += 1
            for pid in sorted(pids):
                stats["offerings"] += 1
                if r:
                    stats["site overlap"] += 1
                if codes:
                    stats["matched pairs"] += 1
                count = sum(len(v) for v in codes.values())
                stats["matched services"] += count
                result.append(
                    {
                        "state": "IA",
                        "year": 2027,
                        "issuer": "25896",
                        "hios_id": pid,
                        "county": county,
                        "network": net,
                        "service_area": ref["area"],
                        "index_product": PRODUCT,
                        "review": "inferred product and network"
                        if count
                        else "no direct amount match",
                        "prior_site_codes": len(r.get("prices", {})),
                        "screen_codes": count,
                        "negotiated": "|".join(sorted(codes.get("negotiated", []))),
                        "fee_schedule": "|".join(sorted(codes.get("fee schedule", []))),
                        "date": DAY,
                        "source_sha256": ref["price_sha256"],
                    }
                )
        require(stats["matched pairs"] > 0, "No local rates for " + net)
    out.mkdir(parents=True, exist_ok=False)
    p = out / "opportunities.csv"
    with p.open("x", newline="") as f:
        w = csv.DictWriter(f, list(result[0]))
        w.writeheader()
        w.writerows(result)
    report = {
        "checked": "2026-12-25",
        "index": TOC,
        "index_sha256": INDEX,
        "puf": {
            "https://download.cms.gov/marketplace-puf/2027/" + k + "-puf.zip": v
            for k, v in PUF.items()
        },
        "inputs": inputs,
        "route": NETWORKS,
        "summary": summaries,
        "files": {p.name: digest(p)},
        "limits": [
            "Product-level December evidence only. No 2027 participation confirmation. All matched services duplicate earlier site summaries.",
            "Require both quartile amounts in the same county, network, basis and service code. Billing group summaries can contain medians absent as raw prices. The matching groups can differ from those underlying the summary.",
            "Only the exact HMO and UnityPoint labels qualify. Do not combine the two archive rosters. Exclude ambiguous counties and the POS and Avesis groups.",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    print(dict(summaries))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root", "site", "docs", "out"):
        parser.add_argument(k, type=Path)
    run(**vars(parser.parse_args()))

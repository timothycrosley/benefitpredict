"""Wisconsin Quartz. Compare hospital terms from the cross-state rate ZIP with the individual WI TOC."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
import ijson

from scripts.discovery_ga_facilities import location, token
from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import CROSSWALK, REG, ROOT, legal
from scripts.discovery_wellmark import PUF

HOST = "https://mrf.healthsparq.com/quartz-egress.nophi.kyruushsq.com/prd/mrf/QUARTZ_I/QUARTZ/2026-12-01/"
INDEX = "442b731c8d1e5c6b87c75a2c0028d41a7729f662c726cc8c13717ba05638f5b4"
SHA = "254c6ecfc3acc04c7b7f8f13b350da75de4590a0fc41ab8f6314e271b9f1bea3"
TOC = HOST + "tableOfContents/2026-12-01_QUARTZ-INDIVIDUAL--QHBPC-WI-_index.json.gz"
RATES = (
    HOST
    + "inNetworkRates/2026-11-02_QUARTZ-SELECT-INDIVIDUAL--QHPMC-MN-_70373MN004001200-SELECT-BRNZ--VIS---8-200-HSA-DIRECT_in-network-rates.zip"
)
BASE = "https://apps.quartzbenefits.com/cmsfiles/"
FILES = {
    "directory": (
        "mr37833WI-90d93493bd61eb59",
        "CMS-INDEX-JSON.json",
        "73dfd6374d1e2464e8c480fe1b4539825c38773bd47d9329972244acf999ba6e",
    ),
    "roster": (
        "provider-3cc2c783759f19bd",
        "PROVIDERS6.json",
        "72d9e72e7e39b169e452016181f385c50ed9252b510cc495dc551a7cefb74489",
    ),
    "carrier": (
        "plan-c4e71aa9b56eb555",
        "PLANS.json",
        "ff9daf50725be5576303f618db2faf2282c434d804e47a8d4f3705db75de4478",
    ),
}
MARKETS = {
    "WIS001": ("WIN001", "Quartz One Achieve with UW Health", ("ONE ACHV W/UWH",)),
    "WIS003": ("WIN002", "Quartz Gundersen Performance", ("GUN PERF", "GUND PERF")),
    "WIS004": ("WIN001", "Quartz One Achieve with Gundersen", ("ONE ACHV W/GHS",)),
}
ISSUER = "37833"
OUTCOMES = {"1023187416": 560001, "1841376183": 860001}
EXPIRY = "2026-12-31"
SERVICE = ["21", "25", "51", "55", "61"]


def products(data):
    require(
        data["version"] == "2.2.1"
        and data["reporting_entity_name"] == "Quartz Health Solutions, Inc."
        and data["last_updated_on"] == "2026-12-01",
        "TOC identity",
    )
    (s,) = [s for s in data["reporting_structure"] if s.get("in_network_files")]
    require(
        [file["location"] for file in s["in_network_files"]] == [RATES],
        "Additional expense file",
    )
    found = Counter()
    for p in s["reporting_plans"]:
        require(
            p["issuer_name"].upper() == "QUARTZ INDIVIDUAL (QHBPC WI)"
            and p["plan_id_type"] == "hios"
            and p["plan_market_type"] == "individual"
            and p["plan_id"] in {"37833WI038", "37833WI051", "37833WI054"},
            "Review product",
        )
        label = p["plan_sponsor_name"]
        if not label.startswith("HIM QTZ "):
            continue
        (area,) = [
            area
            for area, (_, _, prefixes) in MARKETS.items()
            if label[8:].startswith(prefixes)
        ]
        found[p["plan_id"], area] += 1
    require(
        len(found) == 9 and len(s["reporting_plans"]) == 324, "Review service areas"
    )
    return found


def puf(path):
    with (
        ZipFile(path) as z,
        io.TextIOWrapper(z.open(path.stem + ".csv"), encoding="utf-8-sig") as f,
    ):
        for r in csv.DictReader(f):
            if (
                r["IssuerId"] == ISSUER
                and r["MarketCoverage"] == "Individual"
                and r["DentalOnlyPlan"] == "No"
            ):
                require(
                    r["BusinessYear"] == "2027" and r["StateCode"] == "WI",
                    "Wrong PUF market",
                )
                yield r


def catalogue(paths):
    with gzip.open(paths["toc"]) as f:
        sources = products(json.load(f))
    net = {r["NetworkId"]: r["NetworkName"] for r in puf(paths["network"])}
    require(
        net
        == {"WIN001": "Quartz One Achieve", "WIN002": "Quartz Gundersen Performance"},
        "Network drift",
    )
    areas = defaultdict(set)
    for r in puf(paths["service-area"]):
        a = r["ServiceAreaId"]
        require(
            r["CoverEntireState"] == "No"
            and r["PartialCounty"] == "No"
            and not r["ZipCodes"]
            and r["ServiceAreaName"] == MARKETS[a][1],
            "Review area",
        )
        areas[a].add(r["County"])
    require(
        sum(map(len, areas.values())) == len(set.union(*areas.values())) == 12,
        "Area overlap",
    )
    index = json.loads(paths["directory"].read_bytes())
    require(
        index["plan_urls"] == [BASE + "PLANS.json"]
        and BASE + "PROVIDERS6.json" in index["provider_urls"],
        "Directory reference",
    )
    issuer = {}
    for r in json.loads(paths["carrier"].read_bytes()):
        if 2027 not in r["years"]:
            continue
        pid = r["plan_id"]
        require(
            pid not in issuer
            and r["network"] == [{"network_tier": "PREFERRED"}]
            and r["plan_id_type"] == "HIOS-PLAN-ID"
            and r["last_updated_on"] == "2026-12-15",
            "Directory scope",
        )
        issuer[pid] = r["marketing_name"]
    catalog = {}
    for r in puf(paths["plan-attributes"]):
        if not r["PlanId"].endswith("-01"):
            continue
        pid = r["StandardComponentId"]
        a = r["ServiceAreaId"]
        network, name, _ = MARKETS[a]
        require(
            r["PlanId"] == pid + "-01"
            and r["HIOSProductId"] == pid[:10]
            and r["PlanType"] == "HMO"
            and r["ChildOnlyOffering"] == "Allows Adult and Child-Only"
            and r["QHPNonQHPTypeId"] == "Both"
            and r["MultipleInNetworkTiers"] == "No"
            and r["NetworkId"] == network
            and sources[pid[:10], a] > 0
            and issuer[pid].removeprefix(r["PlanMarketingName"]) in {" O/E", " DIRECT"},
            "Check variant",
        )
        for county in sorted(areas[a]):
            require((pid, county) not in catalog, "Duplicate offering")
            catalog[pid, county] = {
                "plan_id": pid,
                "county": county,
                "product": pid[:10],
                "network_id": network,
                "network": net[network],
                "area": a,
                "area_name": name,
                "cms_name": r["PlanMarketingName"],
                "carrier_name": issuer[pid],
                "sponsor_rows": sources[pid[:10], a],
            }
    require(len(catalog) == 228 and len({k[0] for k in catalog}) == 57, "Catalog scope")
    return catalog


def addresses(r, city, street, postal):
    return any(
        a["state"] == "WI"
        and a["zip"][:5] == postal
        and token(a["city"]) == token(city)
        and location(street) & location(a["address"] + " " + (a.get("address_2") or ""))
        for a in r["addresses"]
    )


def directory(path, eligible, catalog):
    results = {}
    with path.open("rb") as f:
        for r in ijson.items(f, "item"):
            npi = r["npi"]
            if npi not in eligible or "HOSPITAL" not in r.get("facility_type", []):
                continue
            require(
                r["type"] == "FACILITY" and r["last_updated_on"] == "2026-12-15",
                "Facility role",
            )
            s = eligible[npi]
            good = addresses(r, s["city"], s["street"], s["postal"])
            relevant = [
                p["plan_id"]
                for p in r["plans"]
                if 2027 in p["years"]
                and p["plan_id_type"] == "HIOS-PLAN-ID"
                and p["network_tier"] == "PREFERRED"
                and (p["plan_id"], s["county"]) in catalog
            ]
            if not relevant:
                continue
            require(len(relevant) == len(set(relevant)) == 19, "Hospital plan scope")
            if npi in results:
                require(
                    not good and not results[npi]["address_match"],
                    "Multiple facility listings",
                )
                results[npi]["facility"] += " | " + r["facility_name"]
                continue
            results[npi] = dict(
                **s,
                facility=r["facility_name"],
                address_match=good,
                plans=sorted(relevant),
            )
    return results


def term(item, p):
    if p["negotiated_type"] == "percentage":
        return None
    require(
        item["negotiation_arrangement"] == "ffs"
        and not item.get("severity_of_illness")
        and not item.get("covered_services")
        and not item.get("bundled_codes")
        and re.fullmatch(r"\d{3}", item["billing_code"])
        and p["negotiated_type"] == "negotiated"
        and p["billing_class"] == "institutional"
        and p["setting"] == "inpatient"
        and p["service_code"] == SERVICE
        and not p.get("additional_information")
        and not p.get("billing_code_modifier")
        and p["expiration_date"] == EXPIRY,
        "Unreviewed admission term",
    )
    cents = p["negotiated_rate"] * 100
    require(cents == int(cents), "Subcent amount")
    return int(cents)


def terms(path, gids):
    with ZipFile(path) as z, z.open(z.filelist[0]) as f:
        require(
            z.namelist() == [RATES.rsplit("/", 1)[-1].removesuffix(".zip") + ".json"],
            "Rate member drift",
        )
        buf = f.read(11_000_000)
    header = json.loads(buf[: buf.index(b'"in_network"')].rstrip(b", \r\n\t") + b"}")
    require(
        header["version"] == "2.0.1"
        and header["last_updated_on"] == "2026-11-02"
        and header["reporting_entity_name"] == "QUARTZ",
        "Rate metadata",
    )
    groups = {
        g["provider_group_id"]: g
        for g in header["provider_references"]
        if g["provider_group_id"] in gids
    }
    require(groups.keys() == gids, "Provider missing")
    rows = {}
    percentages = Counter()
    for item in ijson.items(io.BytesIO(buf), "in_network.item"):
        kind = item["billing_code_type"]
        if kind == "APC":
            break
        if kind == "APR-DRG":
            continue
        require(kind == "MS-DRG", "Unexpected leading group")
        for ref in item["negotiated_rates"]:
            for gid in gids.intersection(ref["provider_references"]):
                (p,) = ref["negotiated_prices"]
                amount = term(item, p)
                if amount is None:
                    percentages[gid] += 1
                    continue
                key = gid, item["billing_code"]
                require(key not in rows, "Duplicate MS-DRG")
                rows[key] = amount
    return groups, rows, percentages, hashlib.sha256(buf).hexdigest()


def check(db, paths, catalog):
    for name in (
        "registry",
        "geography",
        "prior",
        "basket",
        "providers",
        "rate_providers",
        "rates",
    ):
        db.read_parquet(str(paths[name])).create_view(name)
    old = db.execute(
        "select plan_id,county from prior where year=2027 and starts_with(plan_id,'37833WI') and network is null"
    ).fetchall()
    require(sorted(old) == sorted(catalog), "Prior attribution changed")
    basket = {r[0] for r in db.execute("select distinct code from basket").fetchall()}
    rows = db.execute("""select provider_group_id,billing_code,cast(round(negotiated_rate*100) as integer)
    from rates join rate_providers using(rate_group_id) where rate_group_id<=23239 and billing_code_type='MS-DRG'
    and billing_class='institutional' and negotiated_type='negotiated' and modifiers='' and service_codes='21,25,51,55,61'""").fetchall()
    facilities = db.execute(
        """select distinct h.npi,h.ccn,h.postal,h.street,h.city,h.county,r.organization,p.provider_group_id
        from providers p join geography h using(npi) join registry r using(npi,postal,city,state)
        where h.state='WI' and r.kind='2' and contains(r.tax,'282N') and (r.county is null or r.county=h.county)
        and p.provider_group_id in (select unnest(?)) and h.county in (select unnest(?))""",
        [sorted({r[0] for r in rows}), sorted({k[1] for k in catalog})],
    ).fetchall()
    eligible = {}
    for npi, ccn, postal, street, city, county, org, gid in facilities:
        s = eligible.setdefault(
            npi,
            {
                "npi": npi,
                "ccn": ccn,
                "postal": postal,
                "street": street,
                "city": city,
                "county": county,
                "organization": org,
                "gids": set(),
            },
        )
        require(
            (ccn, postal, street) == (s["ccn"], s["postal"], s["street"]),
            "Multiple sites per NPI",
        )
        s["gids"].add(gid)
    sites = directory(paths["roster"], eligible, catalog)
    gids = set.union(*(s["gids"] for s in sites.values()))
    groups, raw, pcts, prefix = terms(paths["archive"], gids)
    require(
        sorted((g, c, v) for (g, c), v in raw.items())
        == sorted(r for r in rows if r[0] in gids),
        "Normalized price drift",
    )
    screened = []
    offers = []
    prices = []
    for npi, s in sorted(sites.items()):
        ids = sorted(s.pop("gids"))
        pids = s.pop("plans")
        unique = db.execute(
            "select distinct tin,business_name from providers where npi=?", [npi]
        ).fetchall()
        valid = len(unique) == 1 and legal(unique[0][1]) == legal(s["organization"])
        amounts = defaultdict(set)
        for (gid, code), amount in raw.items():
            if gid in ids:
                amounts[code].add(amount)
        conflicts = sum(len(v) > 1 for v in amounts.values())
        issues = []
        if not s["address_match"]:
            issues.append("address")
        if not valid:
            issues.append("billing identity")
        if len(ids) != 1:
            issues.append("multiple groups")
        if conflicts:
            issues.append("competing amounts")
        if len(set.union(*amounts.values())) <= 1:
            issues.append("flat panel")
        screened.append(
            dict(
                **s,
                groups=" ".join(map(str, ids)),
                billing_names=" | ".join(sorted({n for _, n in unique})),
                billing_identities=len(unique),
                codes=len(amounts),
                conflicts=conflicts,
                percentage_rows=sum(pcts[k] for k in ids),
                hold=" | ".join(issues),
            )
        )
        if issues:
            continue
        (gid,) = ids
        group = groups[gid]
        ((tin, name),) = unique
        require(
            "UNITY UW SPECIALIST" in group["network_name"]
            and {
                (g["tin"]["type"], g["tin"]["value"]) for g in group["provider_groups"]
            }
            == {("ein", tin)}
            and any(
                int(npi) in g["npi"] and g["tin"]["business_name"] == name
                for g in group["provider_groups"]
            ),
            "Group evidence",
        )
        for pid in pids:
            r = catalog[pid, s["county"]]
            require(r["area"] == "WIS001", "Review network role")
            offers.append(
                dict(
                    **(s | r),
                    group_id=gid,
                    tier="PREFERRED",
                    billing=name,
                    network_labels=" | ".join(group["network_name"]),
                    scope="historical product inference only",
                )
            )
        for code, values in sorted(amounts.items()):
            (value,) = values
            if 100 <= value <= 25_000_000:
                prices.append(
                    {
                        "npi": npi,
                        "group_id": gid,
                        "code": "MS-DRG-" + code,
                        "cents": value,
                        "basket": "MS-DRG-" + code in basket,
                        "expires": EXPIRY,
                    }
                )
    require(
        {r["npi"]: r["group_id"] for r in offers} == OUTCOMES and len(sites) == 9,
        "Review candidate set",
    )
    return {
        "screen": screened,
        "offerings": offers,
        "prices": prices,
        "catalogue": list(catalog.values()),
    }, prefix


def run(out):
    normalized = ROOT / "normalized/national-20261220" / SHA
    raw = ROOT / "raw/parity20"
    paths = {
        "registry": REG,
        "geography": CROSSWALK / "matches.parquet",
        "receipt": CROSSWALK / "evidence.json",
        "basket": ROOT / "reports/basket-x3jpwbok/basket.parquet",
        "prior": ROOT / "staging/broad-20261223/release/WI/plans.parquet",
        "archive": ROOT / "archive/blobs/25" / (SHA + ".zip"),
        "toc": ROOT / "archive/blobs/44" / (INDEX + ".gz"),
        **{
            k: normalized / (k + ".parquet")
            for k in ("rates", "rate_providers", "providers")
        },
        **{k: raw / (k + "-puf.zip") for k in PUF},
        **{k: raw / v[0] for k, v in FILES.items()},
    }
    checks = json.loads(paths["receipt"].read_bytes())
    expected = {
        "archive": SHA,
        "toc": INDEX,
        "registry": checks["registry"],
        "geography": checks["sha256"],
        **PUF,
        **{k: v[2] for k, v in FILES.items()},
    }
    inputs = {str(p): digest(p) for p in paths.values()}
    require(
        all(inputs[str(paths[k])] == h for k, h in expected.items()), "Updated source"
    )
    catalog = catalogue(paths)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "80MB", "temp_directory": ""}
    ) as db:
        tables, prefix = check(db, paths, catalog)
    out.mkdir(parents=True, exist_ok=False)
    outputs = {}
    for name, rows in tables.items():
        path = out / (name + ".csv")
        with path.open("x", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        outputs[name] = {"rows": len(rows), "sha256": digest(path)}
    counts = Counter(r["npi"] for r in tables["prices"])
    lost = sum(r["codes"] - counts[r["npi"]] for r in tables["screen"] if not r["hold"])
    report = {
        "checked": "2026-12-25",
        "state": "WI",
        "issuer": ISSUER,
        "plan_year": 2027,
        "source_urls": {
            "toc": TOC,
            "archive": RATES,
            **{k: BASE + v[1] for k, v in FILES.items()},
            **{
                k: "https://download.cms.gov/marketplace-puf/2027/" + k + "-puf.zip"
                for k in PUF
            },
        },
        "toc_date": "2026-12-01",
        "archive_date": "2026-11-02",
        "expiry": EXPIRY,
        "directory_date": "2026-12-15",
        "inputs": inputs,
        "outputs": outputs,
        "uncompressed_prefix_sha256": prefix,
        "uncompressed_prefix_bytes": 11_000_000,
        "excluded_out_of_range": lost,
        "basket_prices": sum(r["basket"] for r in tables["prices"]),
        "limits": "HIOS products only. MN ZIP identified by the WI index. Mixed UW and SELECT labels. Individually inferred local admissions only. No 2027 dollar amounts.",
    }
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(outputs, dict(counts), lost, report["basket_prices"], digest(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))

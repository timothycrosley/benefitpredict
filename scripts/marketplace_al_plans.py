"""Recheck Springhill's Alabama UHC product routes, alternate name and inpatient rates.

A matching issuer product does not establish exact plan pricing. The retained
index has a future stamp, and NPPES alternate names do not establish EIN ownership.
"""

import csv
import gzip
import hashlib
import io
import json
import re
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path

import duckdb
import ijson

from scripts import marketplace_ne_plans as ne
from scripts.marketplace_ne_billing import CODES, ENTITY, term
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SOURCE = ROOT / "reports/national-coordination/discovery/uhc-al-ne-v2-078zslrj"
INDEX = ROOT / "cache/discovery19/d881a2ea7a8859f8"
DIRECTORY = ne.RAW / "clinicians-50f5cc69a67ca368"
PLANS = ne.SOURCE / "JSON_PLANS_AL.json"
NPPES = ne.RAW / "NPPES_Data_Dissemination_December_2026_V2.zip"
MEMBER = "othername_pfile_20050523-20261213.csv"
REG = ROOT / "staging/national-providers-20261220/registry.parquet"
CATALOG = ROOT / "staging/broad-20261223/release/AL/plans.parquet"
DIGEST = "670539e834a1b1233f4f04157424d07f69b757b6d56ddb58aacea608f4d5c250"
RAW = ROOT / "raw/marketplace-dec19/blobs/67" / (DIGEST + ".gz")
INPUTS = {
    **{
        p: d
        for p, d in ne.INPUTS.items()
        if p == ne.HOSPITALS or p.name.endswith("-puf.zip")
    },
    SOURCE
    / "manifest.json": "afa8fb89ae99ecbe5ca4c46c93c253bec6f284dd5c4d98ccafa7ea8bf26fd107",
    SOURCE
    / "opportunities.csv": "e052bc551196f28c173bcaa6227364bd30cd32a71f95b547292431e2ba48867e",
    INDEX: "053f74cd0c8966975d67ba93fc7bca5e5bb4a44eeec010b0b59d11cfbbb587d8",
    DIRECTORY: "5e5d1aeefa0fa459da98b95ea60574069d63a3686e32ae8c4d6d63dbe966c26c",
    PLANS: "9c9a4815c08e2c6f37dc9cd4555fa98167f8e764aca6b278d9a2c74024ddf182",
    CATALOG: "d339ab1f17d65e1ceb80e8ff74eb5608fffb06c836bf04a300baafbcb5663eff",
    REG: "f8660ef381b183f929148831254e577804258c3465eb34fbae6b4b0adaed682a",
    RAW: DIGEST,
}
NPI = "1003814971"
GROUP = 1016
ALIAS = "SPRINGHILL MEMORIAL HOSPITAL"
ORG = "SPRINGHILL HOSPITALS, INC"
NETWORK = "Alabama Provider Network"
PRODUCTS = {"69461AL011", "69461AL012"}
EXCLUDED = "69461AL0130001"
NEW = {"69461AL0120007", "69461AL0120011", EXCLUDED}


def aliases(rows):
    dates = sorted(
        date
        for npi, name, kind, date in rows
        if npi == NPI and kind == "3" and name.upper() == ALIAS
    )
    require(dates == ["03/11/2021", "03/16/2007"], "NPPES alternate name mismatch")
    return dates


def routes(index, expected):
    require(
        index["reporting_entity_name"] == ENTITY
        and index["reporting_entity_type"] == "Insurer"
        and index["version"] == "2.0.0"
        and index["last_updated_on"] == "2027-01-01",
        "Unexpected index header",
    )
    found = {}
    for pos, entry in enumerate(index["reporting_structure"]):
        for p in entry["reporting_plans"]:
            pid = p["plan_id"]
            if (
                not pid.startswith("69461AL")
                or p["plan_name"] != "Alabama-Provider-Network"
            ):
                continue
            require(
                pid in PRODUCTS
                and pid not in found
                and p["issuer_name"] == ENTITY
                and p["plan_market_type"] == "individual"
                and p["plan_id_type"] == "HIOS",
                "Unreviewed product",
            )
            (f,) = entry["in_network_files"]
            found[pid] = {"position": pos, "url": f["location"]}
    require(
        found.keys() == PRODUCTS and found == expected, "Missing or changed product"
    )
    return found


def site_plans(db):
    (network,) = ne.puf("network", "AL", "69461")
    area = ne.puf("service-area", "AL", "69461")
    counties = sorted(r["County"] for r in area)
    require(
        network["NetworkId"] == "ALN011"
        and len(counties) == len(set(counties)) == 56
        and "01097" in counties
        and all(
            r["ServiceAreaId"] == "ALS011"
            and r["CoverEntireState"] == "No"
            and r["PartialCounty"] == "No"
            and not r["ZipCodes"]
            for r in area
        ),
        "Area mismatch",
    )
    plans = ne.continuity(
        json.loads(PLANS.read_bytes()),
        ne.puf("plan-attributes", "AL", "69461"),
        16,
        NEW,
    )
    catalog = db.execute(
        "select plan_id,network_name,list(county order by county) from read_parquet(?) where year=2027 and starts_with(plan_id,'69461') group by all",
        [str(CATALOG)],
    ).fetchall()
    require(
        len(catalog) == len(plans) and {p for p, _, _ in catalog} == set(plans),
        "Catalog mismatch",
    )
    for pid, name, served in catalog:
        p = plans[pid]
        require(
            counties == served
            and name == network["NetworkName"]
            and p["network"] == "ALN011"
            and p["area"] == "ALS011",
            "Scope mismatch",
        )
        p["counties"] = counties
    (site,) = db.execute(
        "select npi,ccn,county,postal,city,street from read_parquet(?) h join read_parquet(?) r using(npi,state,county,postal,city) where npi=? and state='AL' and kind='2' and organization=? and county=previous",
        [str(ne.HOSPITALS), str(REG), NPI, ORG],
    ).fetchall()
    keys = ["npi", "ccn", "county", "postal", "city", "street"]
    site = dict(zip(keys, site, strict=True))
    require(site["county"] == "01097" and site["ccn"] == "010144", "Wrong hospital")
    with DIRECTORY.open("rb") as data:
        ((i, row),) = (
            (i, r)
            for i, r in enumerate(ijson.items(data, "item"))
            if r["npi"] == NPI and ne.matched(r, site, "AL")
        )
    require(
        row["facility_name"].upper() == ALIAS, "Alternate name differs from directory"
    )
    ne.check_directory(row, plans)
    del plans[EXCLUDED]
    sites = [
        {
            **site,
            "plan_id": pid,
            "tier": ne.TIER,
            "observed": ne.DATE,
            "directory_index": i,
            "facility": row["facility_name"],
        }
        for pid in plans
    ]
    return plans, sites, network["NetworkName"]


def check_group(g):
    (member,) = g["provider_groups"]
    tin = member["tin"]
    require(
        g["network_name"] == [NETWORK]
        and g["provider_group_id"] == GROUP
        and member["npi"] == [NPI]
        and tin["type"] == "ein"
        and re.fullmatch("[0-9]{9}", tin["value"])
        and tin["business_name"] == ALIAS,
        "Conflicting billing group",
    )


def billing():
    seen = set()
    with gzip.open(RAW) as f:
        header = {}
        for prefix, event, value in ijson.parse(f):
            if prefix == "provider_references":
                break
            if event == "string":
                header[prefix] = value
    require(
        header["reporting_entity_name"] == ENTITY.replace("-", " ")
        and header["reporting_entity_type"] == "Insurer"
        and header["last_updated_on"] == "2026-12-01"
        and header["version"] == "2.0.0",
        "Wrong billing file",
    )
    with gzip.open(RAW) as f:
        for g in ijson.items(f, "provider_references.item"):
            gid = g["provider_group_id"]
            require(gid not in seen, "Duplicate group")
            seen.add(gid)
            if gid == GROUP or any(NPI in m["npi"] for m in g["provider_groups"]):
                check_group(g)
    require(GROUP in seen, "Missing billing group")
    prices = defaultdict(list)
    with gzip.open(RAW) as f:
        for r in ijson.items(f, "in_network.item"):
            if r["billing_code_type"] != "MS-DRG":
                continue
            for part in r["negotiated_rates"]:
                if GROUP not in part.get("provider_references", []):
                    continue
                require(
                    r["negotiation_arrangement"] == "ffs"
                    and r["billing_code_type_version"] == "2026"
                    and not r["severity_of_illness"]
                    and re.fullmatch("0[0-9]{3}", r["billing_code"]),
                    "Unexpected code basis",
                )
                prices[r["billing_code"]].extend(part["negotiated_prices"])
    return {
        "MS-DRG-" + k[-3:]: term(v)
        for k, v in prices.items()
        if any(p["negotiated_type"] == "negotiated" for p in v)
    }


def audit():
    for path, digest in INPUTS.items():
        require(hashfile(path) == digest, f"Source drift {path}")
    manifest = json.loads((SOURCE / "manifest.json").read_bytes())
    al = manifest["states"]["AL"]
    route = routes(json.loads(INDEX.read_bytes()), al["product_routes"])
    with zipfile.ZipFile(NPPES) as z:
        require(z.getinfo(MEMBER).file_size < 60000000, "Unexpected alias size")
        content = z.read(MEMBER)
    inputs = {str(k): v for k, v in INPUTS.items()}
    key = f"{NPPES}!{MEMBER}"
    inputs[key] = hashlib.sha256(content).hexdigest()
    require(inputs[key] == manifest["inputs"][key], "Alternate names drift")
    dates = aliases(
        csv.reader(io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig"))
    )
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "400MB", "max_temp_directory_size": "0GB"}
    ) as db:
        plans, sites, name = site_plans(db)
    require(
        set(plans) == set(al["target_plans"])
        and {p["product"] for p in plans.values()} == PRODUCTS
        and str(RAW) == al["archive"]
        and al["sha256"] == DIGEST,
        "Wrong route",
    )
    rates = billing()
    with (SOURCE / "opportunities.csv").open(newline="") as data:
        rows = [r for r in csv.DictReader(data) if r["state"] == "AL"]
    require(
        len(rates) == 13
        and len(rows) == 195
        and {(r["plan_id"], r["code"]) for r in rows}
        == {(pid, code) for pid in plans for code in rates},
        "Incomplete handoff",
    )
    for r in rows:
        require(
            all(
                r[k] == v
                for k, v in sites[0].items()
                if k not in ("plan_id", "directory_index")
            )
            and r["sha256"] == DIGEST
            and r["organization"] == ORG
            and r["business_name"] == ALIAS
            and r["network"] == NETWORK
            and r["product"] == r["plan_id"][:10]
            and r["plan_label"] == plans[r["plan_id"]]["issuer_name"]
            and r["group_id"] == str(GROUP)
            and r["expiration_date"] == "9999-12-31"
            and r["alias_dates"] == " ".join(dates)
            and r["cents"] == str(rates[r["code"]])
            and r["basket_unit"] == str("0" + r["code"][-3:] in CODES),
            "Row mismatch",
        )
    basket = [r for r in rows if r["basket_unit"] == "True"]
    require(len(basket) == 30, "Incomplete basket")
    return {
        "plans": plans,
        "sites": sites,
        "network_name": name,
        "routes": route,
        "inputs": inputs,
        "alias_dates": dates,
        "rates": rates,
        "rows": basket,
        "excluded_plan": EXCLUDED,
        "scope": "Product inference only. December 2026 file with January 2027 index stamp. NPPES alternate name, no independent EIN match.",
    }


if __name__ == "__main__":
    report = audit()
    with reservation(5000000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="al-69461-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        out = folder / "report.json"
        out.write_text(json.dumps(report, indent=2, sort_keys=True))
        print(out, hashfile(out))

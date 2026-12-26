"""Verify Barrow's billing link without treating a mixed setting as inpatient only."""

import hashlib
import json
import tempfile
from compression import zstd
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_ga_institutional import INPUTS, checked
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BARROW = "1881144889"
NAME = "Northeast Georgia Medical Center Barrow LLC"
CACHE = ROOT / "raw/national-coverage/ga-alliant-0arx5qni"


def controls(record):
    require(
        record["type"] == "FACILITY"
        and record["facility_name"] == NAME
        and record["facility_type"] == ["Hospital"]
        and record["last_updated_on"] == "2026-12-15",
        "Wrong directory record",
    )
    (a,) = record["addresses"]
    require(
        (a["city"], a["state"], a["zip"], a["address"])
        == ("Winder", "GA", "30680", "316 N Broad St"),
        "Site mismatch",
    )
    return {
        p["plan_id"]
        for p in record["plans"]
        if 2027 in p["years"]
        and p["network_tier"] == "PREFERRED"
        and p["plan_id_type"] == "HIOS-PLAN-ID"
    }


def indexed(doc, url):
    (section,) = [
        s
        for s in doc["reporting_structure"]
        if url in {f["location"] for f in s["in_network_files"]}
    ]
    return {
        p["plan_id"][:14]
        for p in section["reporting_plans"]
        if p["plan_market_type"] == "individual"
        and p["plan_id_type"].lower() == "hios"
        and len(p["plan_id"]) == 16
        and p["plan_id"].endswith("01")
    }


def raw_prices(path, codes, ein):
    with zstd.open(path) as src:
        for ref in ijson.items(src, "provider_references.item"):
            if ref["provider_group_id"] == 374:
                require(
                    ref["network_name"] == ["Alliant Health Plans"], "Wrong network"
                )
                (group,) = [
                    r for r in ref["provider_groups"] if r["tin"]["value"] == ein
                ]
                require(
                    group["tin"]["type"] == "ein"
                    and group["tin"]["business_name"] == NAME
                    and list(map(str, group["npi"])) == [BARROW],
                    "Biller mismatch",
                )
                break
        else:
            raise ValueError("Group missing")
    amounts = {}
    with zstd.open(path) as src:
        for item in ijson.items(src, "in_network.item"):
            code = "MS-DRG-" + item["billing_code"]
            if item["billing_code_type"] != "MS-DRG" or code not in codes:
                continue
            for g in item["negotiated_rates"]:
                if 374 not in g["provider_references"]:
                    continue
                for price in g["negotiated_prices"]:
                    require(
                        item["negotiation_arrangement"] == "ffs"
                        and price["billing_class"] == "institutional"
                        and price["negotiated_type"] == "negotiated"
                        and not price.get("billing_code_modifier")
                        and not price.get("additional_information")
                        and price["service_code"] == ["21", "51", "61"]
                        and price["setting"] == "both"
                        and price["expiration_date"] == "9999-12-31",
                        "Fresh terms review required",
                    )
                    cents = price["negotiated_rate"] * 100
                    require(
                        code not in amounts and cents == int(cents) > 0,
                        "Ambiguous admission",
                    )
                    amounts[code] = int(cents)
    return amounts


def audit():
    name, pin, network = INPUTS["83761"]
    m = json.loads(
        checked(
            ROOT / "reports/national-coordination/discovery" / name / "manifest.json",
            pin,
        ).read_bytes()
    )
    route = m["route"]
    inp = {Path(p).stem: Path(p) for p in m["inputs"]}
    hpt = checked(
        CACHE / "hpt.txt",
        "519af8d54d72815711e28f11e78522970801de31c8e3791f85bbc470812fdbee",
    ).read_text()
    (url,) = [
        s.split(": ", 1)[1]
        for s in hpt.splitlines()
        if s.startswith("mrf-url:") and "_ngmc-barrow,-llc_" in s
    ]
    ein = url.split("/")[-1].split("_")[0]
    h = route["sha256"]
    doc = zstd.decompress(
        (ROOT / "archive/blobs" / h[:2] / (h + ".json.zst")).read_bytes()
    )
    require(hashlib.sha256(doc).hexdigest() == h, "Index changed")
    listed = indexed(json.loads(doc), route["price_url"])
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "185MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for table in (
            "providers",
            "rates",
            "rate_providers",
            "matches",
            "basket",
            "plans",
            "registry",
        ):
            path = inp[table]
            d.read_parquet(checked(path, m["inputs"][str(path)])).create_view(table)
        q = d.execute
        ids = {
            p
            for (p,) in q(
                "select distinct plan_id from plans where network=? and county='13013' and year=2027",
                [network],
            ).fetchall()
        }
        require(len(ids) == 20 and len(ids & listed) == 17, "Index controls changed")
        require(
            q(
                "select distinct ccn from matches join registry using(npi,city,postal,state) where npi=? and matches.county='13013' and street='316 N BROAD ST' and kind='2' and organization='NGMC BARROW LLC' and city='WINDER' and postal='30680' and state='GA'",
                [BARROW],
            ).fetchall()
            == [("110045",)],
            "Missing location",
        )
        require(
            q(
                "select count(distinct tin),count(distinct npi),countif(tin=? and npi=? and business_name=?) from providers where provider_group_id=374",
                [ein, BARROW, NAME],
            ).fetchone()
            == (5, 9, 1),
            "Billing group changed",
        )
        amounts = q(
            """select 'MS-DRG-'||billing_code, round(negotiated_rate*100)::bigint from rates join rate_providers using(rate_group_id) where provider_group_id=374 and billing_code_type='MS-DRG' and 'MS-DRG-'||billing_code in (select code from basket)"""
        ).fetchall()
        codes = {c for (c,) in q("select code from basket").fetchall()}
    with inp["clinicians-1bd25268604567fc"].open("rb") as f:
        (record,) = [r for r in ijson.items(f, "item") if str(r["npi"]) == BARROW]
    require(ids <= controls(record), "Incomplete preferred participation")
    sha = route["price_sha256"]
    raw = ROOT / "archive/blobs" / sha[:2] / (sha + ".json.zst")
    prices = raw_prices(raw, codes, ein)
    require(
        len(prices) == len(amounts) == 7 and prices == dict(amounts),
        "Raw price mismatch",
    )
    return {
        "private": True,
        "manifest_sha": pin,
        "indexed": sorted(ids & listed),
        "unindexed": sorted(ids - listed),
        "hospital": "110045",
        "county": "13013",
        "npi": BARROW,
        "hpt_file": url,
        "hpt_status": 403,
        "rate_sha": sha,
        "schedule": route["price_date"],
        "basis": "institutional negotiated",
        "setting": "both",
        "pos": ["21", "51", "61"],
        "group": 374,
        "billing_ein_matches_hpt": True,
        "cents": prices,
        "admitted": 0,
        "hold": "Mixed setting and multiple POS. Nine NPIs, five EINs in parent group. HPT file inaccessible. No verified 2027 price.",
    }


if __name__ == "__main__":
    report = audit()
    with reservation(100000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="ga-alliant-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        (out / "review.json").write_text(json.dumps(report, indent=2))
        print(out)

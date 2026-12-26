"""Bounded offline MU Health Care price terms for Missouri's individual exchange."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

import duckdb

from scripts.discovery_methodist import text
from scripts.discovery_mmo import SOURCES, records
from scripts.discovery_rates import cents, digest, require
from scripts.discovery_uhc import REG, ROOT

INDEX = "https://www.muhealth.org/cms-hpt.txt"
HPT = "https://www.muhealth.org/sites/default/files/finance/436003859_university-of-missouri-health-care_standardcharges.csv"
FACT = "https://partner.medica.com/-/media/documents/provider/fact-sheets/fact-sheet-medica-with-mu-health-care.pdf?hash=1A3CB3421F8466034E45BA9EBCDA2ED0&la=en"
LABEL = "Medica with MU Health"
PRODUCT = "53461MO007"
RANGES = {
    "mu": (
        0,
        32767,
        "8184102e1a9caf51ee39f2c23c0185da666455a4ce4c272d625826732cfeec79",
    ),
    "fees": (
        1157000000,
        1164999999,
        "b442937a3cba877a2884a897ab9668e8ac3c6aed900267d43f2cccffef0a5bcb",
    ),
    "drg": (
        1169000000,
        1176999999,
        "76a4815bb1f822ceae30f4967df170c1f8d7e040ecee98b80e48e1e198ad6c67",
    ),
}


def catalogue(db, inputs, document):
    def select(key):
        filename, url, h = SOURCES[key]
        path = ROOT / "raw" / filename
        require(digest(path) == h, "CMS input drift")
        inputs[str(path)] = {"url": url, "sha256": h}
        for r in records(path):
            if (
                r["StateCode"] == "MO"
                and r["BusinessYear"] == "2027"
                and r["IssuerId"] == "53461"
                and r["DentalOnlyPlan"] == "No"
                and r["MarketCoverage"] == "Individual"
            ):
                yield r

    (network,) = [r for r in select("network") if r["NetworkId"] == "MON007"]
    require(network["NetworkName"] == LABEL, "Network drift")
    areas = {}
    for r in select("area"):
        if r["ServiceAreaId"] == "MOS007":
            county = r["County"]
            require(
                r["PartialCounty"] == "No"
                and not r["ZipCodes"]
                and r["ServiceAreaName"] == LABEL + " Care"
                and county not in areas,
                "County ambiguity",
            )
            areas[county] = r
    plans = {}
    for r in select("attributes"):
        if r["NetworkId"] == "MON007" and r["PlanId"].endswith("-01"):
            pid = r["StandardComponentId"]
            require(
                r["PlanId"] == pid + "-01"
                and pid[:10] == r["HIOSProductId"] == PRODUCT
                and pid not in plans
                and r["ServiceAreaId"] == "MOS007"
                and r["PlanMarketingName"].startswith(LABEL + " Care ")
                and r["PlanType"] == "EPO"
                and r["QHPNonQHPTypeId"] == "Both"
                and r["MultipleInNetworkTiers"] == "No"
                and r["PlanEffectiveDate"] == "2027-01-01"
                and r["PlanExpirationDate"] == "2027-12-31",
                "Plan identity",
            )
            plans[pid] = r["PlanMarketingName"]
    prior = db.execute(
        "select plan_id,county,county_name from prior where year=2027 and starts_with(plan_id,?) and network is null order by 1,2",
        [PRODUCT],
    ).fetchall()
    require(
        len(plans) == 8
        and len(areas) == 10
        and sorted((p, c) for p in plans for c in areas)
        == [(p, c) for p, c, _ in prior],
        "Check prior for duplicates",
    )
    names = sorted({v.removesuffix(" County") for _, _, v in prior})
    require(
        "Missouri Service Area: " + ", ".join(names[:-1]) + ", and " + names[-1]
        in document
        and "ID Card Example for 2026 & 2027 (MO)" in document
        and LABEL + " Care" in document
        and "University Hospital" in document
        and "Capital Region Medical Center" in document,
        "Check issuer fact sheet",
    )
    return [
        {
            "plan_id": pid,
            "plan_name": plans[pid],
            "county": c,
            "county_name": name,
            "network_id": "MON007",
            "network": LABEL,
            "area": "MOS007",
            "scope": "eligibility only",
        }
        for pid, c, name in prior
    ]


def verify(folder, inputs):
    for name, (lo, hi, h) in RANGES.items():
        path = folder / (name + ".bin")
        receipt = folder / (name + "-head.txt")
        status = receipt.read_text().lower()
        expected = f"bytes {lo}-{hi}/1246226084"
        require(
            status.startswith(("http 206", "http/2 206"))
            and "content-range: " + expected in status
            and "last-modified: wed, 23 dec 2026 20:37:02 gmt" in status
            and path.stat().st_size == hi - lo + 1
            and digest(path) == h,
            "Source range changed",
        )
        inputs[str(path)] = {
            "url": HPT,
            "sha256": h,
            "range": expected,
            "status": 206,
            "header_sha256": digest(receipt),
        }
    for name, url, h in [
        (
            "www.muhealth.org.txt",
            INDEX,
            "1bafbff5f93be647c99c277f4bc39d177d0ca959b168060b6a59d18448cfc0ce",
        ),
        (
            "fact.pdf",
            FACT,
            "66dd889037da258905a8df7909fa290c398a2f31dec4d5df2ac77e830b721e32",
        ),
    ]:
        path = folder / name
        require(digest(path) == h, "Public document drift")
        inputs[str(path)] = {"url": url, "sha256": h}
    require(
        "mrf-url: " + HPT in (folder / "www.muhealth.org.txt").read_text(),
        "Missing official listing",
    )
    with (folder / "mu.bin").open() as f:
        reader = csv.reader(f)
        header = dict(zip(next(reader), next(reader), strict=True))
        fields = next(reader)
    require(
        header["hospital_name"] == "Curators of the University of Missouri"
        and header["last_updated_on"] == "2026-12-15"
        and header["as_of_date"] == "2026-08-15"
        and header["version"] == "3.0.0"
        and len(header["location_name"].split("|"))
        == len(header["hospital_address"].split("|"))
        == 9,
        "Review system identity",
    )
    return {k: header[k] for k in list(header)[:8]}, fields


def classify(r):
    if (r["payer_name"], r["plan_name"]) != (LABEL, "Exchange"):
        return "different payer or market"
    code = r["code|1"]
    if (
        r["billing_class"] != "Facility"
        or r["modifiers"]
        or r["drug_unit_of_measurement"]
        or r["drug_type_of_measurement"]
        or r["code|2"]
        or r["code|2|type"]
        or r["standard_charge|negotiated_percentage"]
    ):
        return "other conditions"
    kind = r["code|1|type"]
    method = r["standard_charge|methodology"]
    formula = r["standard_charge|negotiated_algorithm"].strip()
    if kind == "MS-DRG":
        require(
            r["setting"] == "Inpatient"
            and re.fullmatch("[0-9]{3}", code)
            and code != "000"
            and not r["code|3"]
            and not r["code|3|type"]
            and method == "Case Rate"
            and formula
            == r["footnote"].strip()
            == "Can be subject to stoploss provisions",
            "Admission terms",
        )
        if r["count"] == "0":
            return "no remits"
        require(
            (r["count"] == "1 through 10" or int(r["count"]) > 0)
            and all(
                r[k] for k in ("median_amount", "10th_percentile", "90th_percentile")
            ),
            "Check historical support",
        )
        category = "conditional admission"
    elif kind == "HCPCS" and re.fullmatch("[0-9]{5}", code):
        if method != "Fee Schedule":
            return "outpatient discounting"
        require(
            r["setting"] == "Outpatient"
            and r["code|3"] == code
            and r["code|3|type"] == "HCPCS"
            and not formula
            and r["footnote"].strip() == "Can be subject to lesser of provisions"
            and r["additional_generic_notes"] == "Per Service Unit Rate",
            "Outpatient terms",
        )
        category = "conditional outpatient"
    else:
        return "out of scope"
    if not 100 <= cents(r["standard_charge|negotiated_dollar"]) <= 25_000_000:
        return "outside limits"
    return category


def read_terms(folder, fields, basket):
    counts = Counter()
    rates = []
    seen = set()
    for name in ("fees", "drg"):
        with (folder / (name + ".bin")).open("rb") as f:
            f.readline()
            lo = RANGES[name][0]
            while True:
                offset = f.tell() + lo
                line = f.readline()
                if not line.endswith(b"\n"):
                    break
                r = dict(
                    zip(
                        fields,
                        next(csv.reader([line.decode()], strict=True)),
                        strict=True,
                    )
                )
                label = classify(r)
                counts[label] += 1
                if not label.startswith("conditional"):
                    continue
                code = ("MS-DRG-" if r["code|1|type"] == "MS-DRG" else "") + r["code|1"]
                require(code not in seen, "Duplicate amount or schedule")
                seen.add(code)
                rates.append(
                    {
                        "code": code,
                        "billing_code_type": r["code|1|type"],
                        "payer": r["payer_name"],
                        "market": r["plan_name"],
                        "billing": r["billing_class"],
                        "setting": r["setting"],
                        "method": r["standard_charge|methodology"],
                        "cents": cents(r["standard_charge|negotiated_dollar"]),
                        "remits": r["count"],
                        "notes": r["additional_generic_notes"].strip(),
                        "condition": r["footnote"].strip(),
                        "basket_code": code in basket,
                        "byte_offset": offset,
                        "byte_length": len(line),
                        "scope": "system only, no site assignment",
                    }
                )
    return rates, counts


def run(folder, out):
    inputs = {}
    header, fields = verify(folder, inputs)
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "60MB", "temp_directory": ""}
    ) as db:
        for k, path in {
            "prior": ROOT / "staging/broad-20261223/release/MO/plans.parquet",
            "registry": REG,
            "basket": ROOT / "reports/basket-x3jpwbok/basket.parquet",
        }.items():
            inputs[str(path)] = {"sha256": digest(path)}
            db.read_parquet(str(path)).create_view(k)
        catalog = catalogue(db, inputs, text(folder / "fact.pdf"))
        npi = header["type_2_npi"].split("|")
        names = db.execute(
            "select npi,organization from registry where npi in (select unnest(?)) and state='MO' and kind='2' order by 1",
            [npi],
        ).fetchall()
        require(
            len(npi) == 3
            and names == sorted((k, header["hospital_name"].upper()) for k in npi),
            "NPPES labels",
        )
        basket = {
            r[0] for r in db.execute("select distinct code from basket").fetchall()
        }
    rates, counts = read_terms(folder, fields, basket)
    report = {
        "checked": "2026-12-25",
        "market": "MO individual",
        "product": PRODUCT,
        "year": 2027,
        "system": header,
        "inputs": inputs,
        "categories": counts,
        "basket_overlap": Counter(r["setting"] for r in rates if r["basket_code"]),
        "expiry": None,
        "limits": "Partial system-level excerpts. Stoploss and lesser-of provisions apply. No full-file duplicate test, site assignment, 2027 dollar amounts or inferred county coverage.",
    }
    out.mkdir(parents=True, exist_ok=False)
    for name, rows in [("system", rates), ("eligibility", catalog)]:
        path = out / (name + ".csv")
        with path.open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        report[name + "_csv"] = {"rows": len(rows), "sha256": digest(path)}
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(counts, report["basket_overlap"], digest(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("build/discovery-medmo"))
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))

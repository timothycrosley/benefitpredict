"""Hospital commercial references. Never use these as matched plan rates."""

import argparse
import csv
import io
import json
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

import duckdb
from national_rates import CODES, US, save

from benefitpredict.warehouse import download_mrf

# Each registry entry pins the hospital NPI and expected county.
VERMONT = {
    "1568419976": (
        "50007",
        "https://www.uvmhealth.org/sites/default/files/030219309_university-of-vermont-medical-center-inc_standardcharges.csv",
    ),
    "1740291400": (
        "50001",
        "https://www.uvmhealth.org/sites/default/files/030181058_porter-hospital-inc_standardcharges.csv",
    ),
    "1508845637": (
        "50023",
        "https://www.uvmhealth.org/sites/default/files/222547186_central-vermont-medical-center-inc_standardcharges.csv",
    ),
    "1730199647": (
        "50017",
        "https://images.pricetransparency.healthcare/gifford-medical-center/030179418_gifford-medical-center_standardcharges.csv",
    ),
    "1144251059": (
        "50019",
        "https://northcountryhospital.org/wp-content/uploads/030185556_north-country-hospital-and-health-center-inc_standardcharges.csv",
    ),
    "1205865789": (
        "50003",
        "https://svmc.org/222563241_Southwestern-Vermont-Medical-Center-Inc._standardcharges.zip",
    ),
    "1255337473": (
        "50025",
        "https://secure.claraprice.net/price-transparency/5f6520a384/machine-readable/030343282_grace-cottage-hospital_standardcharges.json",
    ),
}
PAYERS = {
    "Blue Cross and Blue Shield of Vermont": {
        "BCBS",
        "Blue Cross Blue Shield of Vermont",
    },
    "MVP Health Care": {"MVP", "MVP Health Plan"},
}
PRODUCTS = {
    "Commercial",
    "All Products",
    "All Products - Facility",
    "All Products - Non-Facility",
}


def service(codes):
    allowed = {c for c, t in codes if c and t in ("CPT", "HCPCS")}
    if len(allowed) == 1:
        code = allowed.pop()
        if code.isdigit() and code in CODES:
            return code


def csv_rows(stream, meta):
    rows = csv.reader(stream)
    meta.update(zip(next(rows), next(rows)))
    header = next(rows)
    cols = {key: i for i, key in enumerate(header)}
    wide = [
        (key.split("|")[1:3], i)
        for i, key in enumerate(header)
        if key.startswith("standard_charge|")
        and key.endswith("|negotiated_dollar")
        and key.count("|") == 3
    ]
    pairs = [
        (idx, cols[key + "|type"])
        for key, idx in cols.items()
        if re.fullmatch(r"code\|\d+", key)
    ]
    for row in rows:
        if not row or row[cols["modifiers"]].strip():
            continue
        code = service((row[i], row[j]) for i, j in pairs)
        if code:
            fields = (code, row[cols["setting"]], row[cols["billing_class"]])
            if wide:
                for (payer, product), i in wide:
                    if row[i]:
                        yield *fields, payer, product, row[i]
            else:
                yield (
                    *fields,
                    row[cols["payer_name"]],
                    row[cols["plan_name"]],
                    row[cols["standard_charge|negotiated_dollar"]],
                )


def records(path, meta):
    if path.suffix == ".json":
        data = json.loads(path.read_bytes())
        meta.update({k: "|".join(data[k]) for k in ("type_2_npi", "hospital_address")})
        meta.update({k: data[k] for k in ("hospital_name", "last_updated_on")})
        for item in data["standard_charge_information"]:
            code = service((c["code"], c["type"]) for c in item["code_information"])
            if not code or item.get("modifiers"):
                continue
            for charge in item["standard_charges"]:
                if charge.get("modifiers"):
                    continue
                for p in charge.get("payers_information", []):
                    if not p.get("modifiers"):
                        yield (
                            code,
                            charge["setting"],
                            charge.get("billing_class") or "",
                            p["payer_name"],
                            p["plan_name"],
                            p.get("standard_charge_dollar"),
                        )
    elif path.suffix == ".zip":
        with ZipFile(path) as z:
            (name,) = [
                n for n in z.namelist() if "/" not in n and n.lower().endswith(".csv")
            ]
            with io.TextIOWrapper(z.open(name), encoding="utf-8-sig") as stream:
                yield from csv_rows(stream, meta)
    else:
        with path.open(encoding="utf-8-sig") as stream:
            yield from csv_rows(stream, meta)


def aggregate(rows):
    prices = defaultdict(set)
    for code, setting, billing, payer, product, amount in rows:
        if setting.lower() not in ("outpatient", "both") or billing.lower() not in (
            "facility",
            "professional",
        ):
            continue
        issuer = next(
            (i for i, names in PAYERS.items() if payer.strip() in names), None
        )
        if not issuer or product.strip() not in PRODUCTS or not amount:
            continue
        try:
            cents = Decimal(str(amount)) * 100
        except InvalidOperation:
            continue
        if cents.is_finite() and 0 < cents < 100000000 and cents == int(cents):
            prices[
                issuer, code, billing.lower(), payer.strip() + " · " + product.strip()
            ].add(int(cents))
    return prices


def validate(meta, npi, county, registry):
    state, fips, zip_code = registry[npi]
    address = meta["hospital_address"]
    if (
        state != "VT"
        or fips != county
        or npi != meta["type_2_npi"]
        or not re.search(r"\bVT,?\s+" + zip_code + r"\b", address)
    ):
        raise ValueError("Hospital and NPPES disagree for " + npi)
    date = meta["last_updated_on"]
    return (
        datetime.strptime(date, "%m/%d/%Y" if "/" in date else "%Y-%m-%d")
        .date()
        .isoformat()
    )


def build(cache, download):
    registry = {
        n: (s, c, z)
        for n, s, c, z in duckdb.read_parquet(str(cache / "npi.parquet"))
        .filter("state='VT'")
        .select("npi,state,county,postal")
        .fetchall()
    }
    result = {issuer: {"hospitals": {}, "services": {}} for issuer in PAYERS}
    for npi, (county, url) in VERMONT.items():
        path = cache / "more" / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        meta = {}
        prices = aggregate(records(path, meta))
        updated = validate(meta, npi, county, registry)
        print(meta["hospital_name"], updated, len(prices))
        for (issuer, code, billing, contract), values in sorted(prices.items()):
            entry = result[issuer]
            entry["hospitals"][npi] = {
                "name": meta["hospital_name"],
                "address": meta["hospital_address"].replace("|", " / "),
                "county": county,
                "updated": updated,
                "url": url,
            }
            label = CODES[code][1].replace(", doctor only", "")
            entry["services"].setdefault(label, []).append(
                [npi, billing, contract, min(values), max(values)]
            )
    if not all(d["services"] for d in result.values()):
        raise ValueError("Missing Vermont commercial contracts")
    save(US / "prices/hospitals/VT.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    build(args.cache, args.download)

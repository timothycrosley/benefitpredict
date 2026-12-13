"""Link RxNorm clinical products to CMS community pharmacy acquisition costs."""

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import httpx

from benefitpredict.warehouse import download_mrf

RELEASES = "https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html"
NADAC = "https://data.medicaid.gov/api/1/search?fulltext=NADAC%202026"
OUT = Path(__file__).resolve().parents[1] / "site/us/rx/products.json"


def sources(cache):
    cache.mkdir(parents=True, exist_ok=True)
    page = httpx.get(RELEASES, timeout=60, follow_redirects=True).raise_for_status()
    link = re.search(
        r"https://download\.nlm\.nih\.gov/rxnorm/RxNorm_full_prescribe_\d{8}\.zip",
        page.text,
    )[0]
    download_mrf(link, cache / "rxnorm.zip")
    sets = (
        httpx.get(NADAC, timeout=60, follow_redirects=True)
        .raise_for_status()
        .json()["results"]
        .values()
    )
    data = next(
        d
        for d in sets
        if "Average Drug Acquisition Cost" in d["title"] and d["title"].endswith("2026")
    )
    download_mrf(data["distribution"][0]["downloadURL"], cache / "nadac.csv")


def snapshot(file):
    # Use one complete as-of release, never carry a delisted package forward.
    prices = {}
    stamp = ""
    with file.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            month, day, year = row["As of Date"].split("/")
            date = f"{year}-{month}-{day}"
            if date > stamp:
                stamp = date
                prices.clear()
            if (
                date == stamp
                and row["Pricing Unit"] in {"EA", "GM", "ML"}
                and row["Pharmacy Type Indicator"] == "C/I"
            ):
                ndc = row["NDC"]
                amount = float(row["NADAC Per Unit"])
                if amount > 0 and len(ndc) == 11:
                    prices[ndc] = (row["Pricing Unit"], amount)
    return stamp, prices


def build(rxnorm, nadac):
    date, prices = snapshot(nadac)
    products = {}
    packages = defaultdict(set)
    with ZipFile(rxnorm) as book:
        release = next(
            n for n in book.namelist() if n.startswith("Readme_Full_Prescribe_")
        )
        with book.open("rrf/RXNCONSO.RRF") as f:
            for line in f:
                r = line.decode().split("|")
                if r[11] == "RXNORM" and r[12] in ("SCD", "SBD") and r[16] == "N":
                    products[r[0]] = r[14]
        with book.open("rrf/RXNSAT.RRF") as f:
            for line in f:
                if b"|NDC|RXNORM|" not in line:
                    continue
                r = line.decode().split("|")
                if r[11] == "N" and r[0] in products and r[10] in prices:
                    packages[r[10]].add(r[0])
    values = defaultdict(list)
    for ndc, codes in packages.items():
        if len(codes) == 1:
            values[next(iter(codes))].append(prices[ndc])
    result = {}
    for code, name in products.items():
        if code not in values:
            continue
        units = {unit for unit, _ in values[code]}
        if len(units) != 1:
            continue
        unit = units.pop()
        if unit == "EA":
            # Do not infer how many items are sold in a kit or device.
            match = re.search(r" Oral (Tablet|Capsule)(?: \[[^\]]+\])?$", name)
            if not match:
                continue
            unit = match[1].lower()
        result[code] = [
            name,
            round(median(price for _, price in values[code]), 6),
            unit,
        ]
    return {"date": date, "rxnorm": release, "products": result}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--nadac", type=Path)
    args = ap.parse_args()
    if args.download:
        sources(args.cache)
    data = build(args.cache / "rxnorm.zip", args.nadac or args.cache / "nadac.csv")
    assert len(data["products"]) > 1000
    print(data["date"], len(data["products"]))
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")

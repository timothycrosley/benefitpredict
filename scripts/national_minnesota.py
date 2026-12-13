"""Publish Minnesota's 2027 county benchmarks independently of plan prices."""

import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

SOURCE = "https://mn.gov/commerce-stat/insurance/rates/2027/Rate%20Sheet%20Supplemental%20Table.pdf"
DIGEST = "265fac3d2bfbcb12408320fc607e977c15665fe9a0ffbad49d2de82d2ade8e21"
ISSUERS = {
    "Aspirus": "Aspirus Health Plan",
    "Blue Plus": "Blue Plus",
    "HP Inc": "HealthPartners, Inc.",
    "HPIC": "HealthPartners Insurance Company",
    "MIC": "Medica Insurance Company",
    "Quartz": "Quartz",
}


def parse(raw, county_index):
    names = {row[0].removesuffix(" County"): code for code, row in county_index.items()}
    counties = {}
    for line in raw.splitlines():
        if "$" not in line:
            continue
        name, issuers, total, adult, family = re.fullmatch(
            r"(.+?) ((?:Aspirus|Blue Plus).+?) (\d+) \$ ([\d,]+\.\d\d) \$ ([\d,]+\.\d\d)",
            " ".join(line.split()),
        ).groups()
        fips = names["St. Louis" if name == "Saint Louis" else name]
        companies = [ISSUERS[code] for code in issuers.split(", ")]
        cents = [
            int(Decimal(price.replace(",", "")) * 100) for price in (adult, family)
        ]
        if (
            fips in counties
            or not 0 < cents[0] < cents[1]
            or int(total) != len(companies)
            or len(set(companies)) != len(companies)
        ):
            raise ValueError(line)
        counties[fips] = {"issuers": companies, "adult": cents[0], "family": cents[1]}
    if counties.keys() != county_index.keys():
        raise ValueError("Incomplete county coverage")
    return counties


def build(cache):
    path = cache / "mn.pdf"
    fetch(path, SOURCE)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review updated Minnesota premiums and carrier abbreviations")
    raw = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    counties = parse(raw, json.loads((SITE / "data/MN.json").read_bytes()))
    save(SITE / "standards/MN2027.json", {"source": SOURCE, "counties": counties})


if __name__ == "__main__":
    build(Path(sys.argv[1]))

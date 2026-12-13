"""Extract county-specific 2027 marketplace rate examples from IDOI tables."""

import hashlib
import re
import subprocess
from decimal import Decimal

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

SOURCE = "https://idoi.illinois.gov/content/dam/soi/en/web/insurance/consumers/documents/2027-analysis-of-illinois-on-exchange.pdf"
DIGEST = "059dc0f0789101aedab19efd9e168dcf4ce48698bf3643276a5f9b7f075a8a9e"
# Areas that have different 2027 prices within a rating area carry a county
# footnote. The merged area cells are centered between rows in the PDF.
BRONZE = [1, 2, 2, 3, 4, 4, 4, 5, 5, 6, 7, 7, 8, 9, 10, 10, 11, 12, 13, 13]
OTHERS = [
    1,
    2,
    2,
    3,
    4,
    4,
    4,
    5,
    5,
    5,
    5,
    6,
    6,
    7,
    7,
    8,
    9,
    10,
    10,
    10,
    11,
    12,
    13,
    13,
    13,
]


def table(page, areas, names, regions):
    body, notes = page.split("Notes:")
    groups = {}
    for key, counties in re.findall(
        r"(\d[a-z])\. In \w+ count(?:y|ies) \(([^)]+)\)", " ".join(notes.split())
    ):
        labels = re.split(r", (?:and )?| and ", counties)
        groups[key] = {names[label.lower().replace(" ", "")] for label in labels}
    rows = [line for line in body.splitlines() if "$" in line]
    output = {}
    for line, area in zip(rows, areas, strict=True):
        (item,) = re.findall(
            r"\$[\d.]+\s+(Celtic|HCSC|MercyCare|Oscar|United)(\d[a-z])?\s+\$(\d+\.\d\d)",
            line,
        )
        issuer, key, price = item
        counties = {fips for fips, region in regions.items() if region == str(area)}
        if key:
            if not groups[key] <= counties:
                raise ValueError((area, key))
            counties = groups[key]
        value = (int(Decimal(price) * 100), issuer)
        for county in counties:
            if output.setdefault(county, value) != value:
                raise ValueError("Conflicting Illinois prices in " + county)
    if output.keys() != regions.keys():
        raise ValueError("Incomplete Illinois price table")
    return output


def references(cache, names, regions):
    path = fetch(cache / "illinois.pdf", SOURCE)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review changed Illinois exchange analysis and county notes")
    pages = subprocess.check_output(
        ["pdftotext", "-layout", path, "-"], text=True
    ).split("\f")
    tables = [
        table(pages[i - 1], BRONZE if i == 14 else OTHERS, names, regions)
        for i in (14, 18, 20, 16)
    ]
    result = {}
    for county in sorted(regions):
        entries = [t[county] for t in tables]
        # Page 16 sometimes exceeds the reported second-lowest price on
        # page 18. Keep the independently checked benchmark, omit the low.
        conflict = entries[3][0] > entries[1][0]
        if conflict:
            entries.pop()
        result[county] = {
            "baseAge": 21,
            "rates": [[amount * 12 for amount, _ in entries]],
            "issuers": [issuer for _, issuer in entries],
        }
    return result

"""Build the on-demand Harvard Pilgrim Core ME retail formulary."""

import bisect
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pdfplumber

if __package__:
    from .national import SITE, save
    from .national_drug_labels import labels
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_drug_labels import labels
    from national_sbc import fetch

SOURCE = "https://contenthub-aem.optumrx.com/content/dam/contenthub/rx-assets/en/documents/clients/harvard-pilgrim/hphc-formulary-documents/2027-oe/HPHC-Core-ME-5T-Comprehensive.pdf"
DIGEST = "d89c1f49b2b145fe01a75ea0f8f19894f994e886ac2ce678742a059dc8b4aa07"


def entries(page):
    # Rows have horizontal rules, but only the header and category bands
    # have vertical borders. Text in each column can wrap independently.
    edges = sorted({round(x["bottom"], 1) for x in page.lines + page.rects})
    rows = [[[], [], []] for _ in edges]
    for word in page.extract_words():
        index = bisect.bisect(edges, word["top"])
        if index < len(rows):
            column = bisect.bisect([329, 384], word["x0"])
            rows[index][column].append(word["text"])
    if rows[0][0] != ["DRUG", "NAME"] or rows[0][1] != ["TIER"]:
        raise ValueError(f"Review Maine formulary layout on page {page.page_number}")
    for cells in rows[1:]:
        name, tier, notes = [" ".join(cell) for cell in cells]
        if not tier and not notes:
            continue
        if not name or tier not in ("1", "2", "3", "4", "5", "$0", "MD"):
            raise ValueError((page.page_number, cells))
        notes = notes.replace(
            "Specialty Pharmacy Medication Program is not required for Rhode Island Plans.",
            "",
        ).strip()
        notes = notes.replace(
            "For plans subject to the cancer mandate this drug may have a cost share of $0. Please check your benefit document.",
            "Check whether cancer coverage rules waive your cost.",
        )
        notes = notes.replace(
            "This medication is only covered if your plan includes an infertility benefit. Check your benefit documents. Must use Fuze Health. Not required for Rhode Island Plans.",
            "Requires infertility coverage and Fuze Health.",
        )
        yield name.replace("- ", "-"), tier, notes, page.page_number


def strengths(name, ids):
    # The list capitalizes brands. Never drop salts, combine ingredients or
    # map releases that aren't explicit in the clinical product description.
    match = re.fullmatch(
        r"([a-z]+(?: [a-z]+)*) oral (tablet|capsule) (delayed release )?(.+)", name
    )
    if not match:
        return []
    ingredient, form, release, values = match.groups()
    doses = values.split(", ")
    if not all(re.fullmatch(r"\d+(?:\.\d+)? (?:mcg|mg)", dose) for dose in doses):
        return []
    return [
        [dose, ids.get(f"{ingredient} {dose} {release or ''}oral {form}")]
        for dose in doses
    ]


def build(cache):
    path = fetch(cache / "core.pdf", SOURCE)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review Core ME 5-tier changes, dates and column positions")
    rows = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[3:120]:
            rows.extend(entries(page))
            page.close()
    if Counter(r[1] for r in rows) != {
        "1": 97,
        "2": 985,
        "3": 416,
        "4": 397,
        "5": 176,
        "MD": 77,
        "$0": 265,
    }:
        raise ValueError("Review Maine drug tiers")
    prices = json.loads((SITE / "rx/products.json").read_bytes())
    ids = labels(cache.parent / "rxnorm.zip", prices)
    choices = {}
    for name, tier, _, _ in rows:
        if tier.isdigit():
            options = strengths(name, ids)
            if any(code for _, code in options):
                choices[name] = options
    save(
        SITE / "standards/ME2027-retail.json",
        {"source": SOURCE, "updated": "Nov 15, 2026", "rows": rows, "choices": choices},
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))

"""Rebuild the four January BCBSIL exchange drug lists and exact generic price matches."""

import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import pdfplumber

if __package__:
    from .national import SITE, save
    from .national_drug_labels import labels
    from .national_nm_retail import clear_matches
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_drug_labels import labels
    from national_nm_retail import clear_matches
    from national_sbc import fetch

BASE = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_IL_"
# First and last PDF pages with tier tables, row count before deduplication.
LISTS = {
    "rx27-4T": (
        16,
        149,
        3666,
        "bd876b13e2aa66b65f1deeb692b1e3c5d675ab818e96a346e2bee95353df81a0",
    ),
    "rx27-6T": (
        18,
        153,
        3752,
        "01a32e95291dc470c21e56477e41a7b9e71aba59231c10738a681674d5656c99",
    ),
    "rx27h-4T": (
        18,
        129,
        2873,
        "d91df521f9c469969b18b1bb7ea80cfe0ebc0b3eb2449fed80d3be0dd996b89e",
    ),
    "rx27h-6T": (
        20,
        132,
        2960,
        "c311e86b93e915df61dc333502806740cd964016459e2190972649bfbb26113e",
    ),
}


def read(cache, key, url):
    first, last, count, digest = LISTS[key]
    path = fetch(cache / (key + ".pdf"), url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review changes to " + url)
    entries = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[first - 1 : last]:
            for table in page.extract_tables():
                for row in table:
                    name, tier, note = [" ".join((cell or "").split()) for cell in row]
                    if tier in ("", "Tier"):
                        continue
                    if (
                        not name
                        or not 1 <= int(tier) <= int(key[-2])
                        or re.sub(
                            r"\([^)]*\)|\b(?:AC|IC|CW|LD|OC|PA|QL|SP|ST)\b|[, ]",
                            "",
                            note,
                        )
                    ):
                        raise ValueError(row)
                    entries.append((page.page_number, name, int(tier), note))
            page.close()
    if len(entries) != count:
        raise ValueError(key)
    return entries


def strengths(name):
    # Only split simple single-ingredient oral listings with the same unit on
    # every strength. Leave liquids, ratios and combination products intact.
    simplified = name.replace(" (base equiv)", "")
    match = re.fullmatch(
        r"([a-z]+(?: [a-z]+)*? (?:ec tab|tab dr|tab delayed release|tab|cap|cap dr|cap delayed release)) (.+)",
        simplified,
    )
    if match:
        prefix, doses = match.groups()
        parts = doses.split(", ")
        if all(re.fullmatch(r"\d+(?:\.\d+)? (?:mg|mcg)", dose) for dose in parts):
            return [prefix + " " + dose for dose in parts]
    return [name]


def catalog(tables, ids, products):
    listings = defaultdict(dict)
    conflicts = defaultdict(set)
    for key, entries in tables.items():
        for page, name, tier, note in entries:
            for label in strengths(name):
                found = listings[label].setdefault(key, [tier, note, page])
                if found[:2] != [tier, note]:
                    conflicts[label, key].update([found[1], note])
    rows = []
    for name, tiers in sorted(listings.items(), key=lambda x: x[0].lower()):
        for key in list(tiers):
            if (name, key) in conflicts:
                notes = " / ".join(sorted(filter(None, conflicts[name, key])))
                tiers[key] = [None, notes, tiers[key][2]]
        # A grouped listing with multiple strengths must never be priced
        # from whichever one happens to have a benchmark.
        codes = (
            clear_matches(
                [(name.replace(" hcl ", " hydrochloride "), None, None, None)],
                ids,
                products,
            )
            if "," not in name
            else {}
        )
        rows.append([name, next(iter(codes)) if len(codes) == 1 else None, tiers])
    return rows


def build(cache, rxnorm):
    urls = {
        key: BASE + key[-2:] + ("_HMO_POS" if "h-" in key else "") + "_HIM.pdf"
        for key in LISTS
    }
    tables = {key: read(cache, key, url) for key, url in urls.items()}
    prices = json.loads((SITE / "rx/products.json").read_bytes())
    rows = catalog(tables, labels(rxnorm, prices), prices["products"])
    save(SITE / "standards/IL2027-retail.json", {"urls": urls, "rows": rows})


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))

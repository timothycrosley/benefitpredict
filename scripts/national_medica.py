"""Medica individual drug lists for four 2027 markets and historical Minnesota."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch

BASE = "https://www.medica.com/-/media/Documents/Pharmacy/Individual/2027/2027-IFB-Formulary-"
# Issuer, plan count, last table page before the index, counts by tier, file hash.
MINNESOTA = (
    "31616",
    84,
    112,
    (370, 1104, 349, 172, 335),
    "2dc9c4d9bdd55f68cc52a28267629d679b7a18f9ba4b0b78867d213d1fab1fe0",
)
MARKETS = {
    "MO": (
        "53461",
        16,
        110,
        (367, 1099, 341, 159, 330),
        "faec90a8954d14a4f6a1414af2335f7cda52707a5449f519f3e95804e85181a8",
    ),
    "ND": (
        "73751",
        16,
        109,
        (367, 1082, 339, 139, 322),
        "65e2c4c699e7f0643295e7771ffe6da1029cb73c35ebdbdb96b35e3608e7a8c7",
    ),
    "NE": (
        "20305",
        10,
        108,
        (367, 1083, 333, 138, 323),
        "b81911b1b2394df66918d3449a300063f1d1f2e782f53ea1cdcec9284c40e624",
    ),
    "WI": (
        "57845",
        18,
        112,
        (367, 1103, 352, 165, 338),
        "c482a7ed8610d0bc03e929bca135793f29b078420daed2399eca9c1776e76bc4",
    ),
}
TIERS = {
    "1": "Tier 1 · ACA preventive",
    "2": "Tier 2 · Preferred generic",
    "3": "Tier 3 · Preferred brand or non-preferred generic",
    "4": "Tier 4 · Non-preferred brand or generic",
    "5": "Tier 5 · Specialty",
}
NOTES = {
    "ACA": "Check preventive eligibility",
    "OTC": "Over the counter",
    "SP": "Specialty pharmacy",
    "LA": "Limited distribution",
    "MAT": "Medication-assisted treatment",
}

# Some cells lose borders in the PDF table grid. Transcribed from the
# pinned pages and checked against the tier column below.
REPAIRS = {
    ("MN", 61): ("permethrin topical cream 5 %", "2", ""),
    ("MN", 98): ("levobunolol ophthalmic (eye) drops 0.5 %", "2", ""),
    ("MN", 107): ("alfuzosin oral tablet extended release 24 hr 10 mg", "2", ""),
    ("NE", 26): ("divalproex oral capsule, delayed rel sprinkle 125 mg", "2", ""),
    ("ND", 26): ("divalproex oral capsule, delayed rel sprinkle 125 mg", "2", ""),
    ("NE", 60): (
        "bupropion hcl (smoking deter) oral tablet extended release 12 hr 150 mg",
        "1",
        "ACA",
    ),
}


def extract(path, last):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[10:last]:
            rows = []
            for table in page.extract_tables():
                if table[:2] != [
                    ["Drug Name", "Drug", "Requirements\n/ Limits"],
                    [None, "Tier", None],
                ]:
                    raise ValueError(page.page_number)
                for i, (name, tier, note) in enumerate(table[2:], 2):
                    if name is None or tier is None:
                        continue
                    # The tier column can span two cells within one drug row.
                    # A digit on the boundary is sometimes in the lower cell.
                    if not tier:
                        empty, tier, blank = table[i + 1]
                        if empty is not None or blank is not None or not tier:
                            raise ValueError((page.page_number, name))
                    rows.append(
                        (
                            " ".join(name.replace("-\n", "-").split()),
                            tier,
                            " ".join(note.split()),
                        )
                    )
            if repair := REPAIRS.get((path.stem, page.page_number)):
                rows.append(repair)
            # Independently check all tier digits in both printed columns.
            printed = Counter(
                w["text"]
                for w in page.extract_words()
                if (172 < w["x0"] < 205 or 425 < w["x0"] < 455)
                and w["text"] in TIERS
                and w["top"] < 723
            )
            if printed != Counter(tier for _, tier, _ in rows):
                raise ValueError((path, page.page_number))
            for row in rows:
                yield page.page_number, *row
            page.close()


def rule(page, name, tier, note):
    label = TIERS[tier]
    flags = "".join(
        "1" if re.search(rf"\b{k}\b", note) else "0" for k in ("PA", "ST", "QL")
    )
    details = []
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
        details.append("Strength unspecified")
    for c in note.split("; "):
        if not c or c in ("PA", "ST", "Per day", "per day"):
            continue
        if c.startswith("QL ("):
            details.append(c[4:-1])
        elif c in NOTES:
            details.append(NOTES[c])
        elif c.startswith(
            ("Coverage for", "ND only:", "MN:", "Covered for MN", "PPI:", "GH:", "NSA:")
        ):
            label += " · Check eligibility"
            details.append(c)
        else:
            raise ValueError(c)
    details.append(f"PDF page {page}")
    return label, flags, " · ".join(details)


def build(cache, state, products):
    _, _, last, counts, digest = MINNESOTA if state == "MN" else MARKETS[state]
    year = 2026 if state == "MN" else 2027
    url = BASE.replace("2027", str(year)) + state + ".pdf"
    path = fetch(cache / (state + ".pdf"), url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review changed Medica list " + state)
    rows = []
    rules = {}
    tiers = Counter()
    for page, name, tier, note in extract(path, last):
        tiers[tier] += 1
        rows.append(
            [name, rules.setdefault(rule(page, name, tier, note), len(rules)), ""]
        )
    if tuple(tiers[k] for k in TIERS) != counts:
        raise ValueError((state, tiers))
    rows.sort()
    # Oral oncology exceptions and preventive eligibility require confirmation.
    strengths = matched_strengths(
        rows, list(rules), products, {TIERS[k] for k in "234"}
    )
    return {
        "sources": [url],
        "year": year,
        "rows": rows,
        "rules": list(rules),
        "strengths": strengths,
    }


def add(cache, out, root, mapping):
    files = set()
    products = json.loads((root / "rx/products.json").read_bytes())["products"]
    for state, (issuer, count, *_) in {**MARKETS, "MN": MINNESOTA}.items():
        ids = set()
        for path in (root / "data" / state).glob("*.json"):
            data = json.loads(path.read_bytes())
            for p in data["plans"]:
                if not p["id"].startswith(issuer + state):
                    continue
                if state == "MN":
                    if (
                        data["year"] != 2026
                        or p["issuer"] != "Medica Insurance Company"
                    ):
                        raise ValueError("Review Minnesota Medica plan " + p["id"])
                elif (
                    data["year"] != 2027
                    or p["issuer"] != "Medica"
                    or p["links"]["Drug list"]
                    != f"https://www.Medica.com/{state}DrugList-2027"
                ):
                    raise ValueError("Review Medica link for " + p["id"])
                ids.add(p["id"])
        if len(ids) != count or ids.intersection(mapping[state]):
            raise ValueError("Review Medica roster for " + state)
        data = build(cache / "medica", state, products)
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        mapping[state].update(dict.fromkeys(sorted(ids), key))
        files.add(key)
    return files

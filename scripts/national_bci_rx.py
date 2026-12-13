"""Blue Cross of Idaho's 2027 qualified health plan list, excluding Access plans."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch

URL = "https://res.cloudinary.com/bluecrossofidaho/image/upload/v1790868831/web/pdfs/pharmacy/2027/2027-Blue-Cross-of-Idaho-QHP-Formulary.pdf"
DIGEST = "20e8f4c6faa1d49ad674e9b8e9ad0af44a33ad7ec5dee49c5daf13d25f178fcb"
TIERS = {
    "1": "Preferred generic",
    "2": "Non-preferred generic",
    "3": "Preferred brand",
    "4": "Non-preferred brand",
    "5": "Preferred specialty",
    "6": "Non-preferred specialty",
    "ACA": "ACA preventive · Check eligibility",
}
NOTES = {
    "SP": "Specialty pharmacy may be required, 30-day limit",
    "PREV": "Check HSA preventive eligibility",
    "AL": "Age limit",
    "TF": "First month may require two 15-day fills",
}


def read_rows(path):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[4:135]:
            (table,) = page.extract_tables()
            if table[0] != ["Drug", "Reference", "Tier", "Notes"]:
                raise ValueError(page.page_number)
            for name, reference, tier, notes in table[1:]:
                if tier is None and name.startswith("*"):
                    continue
                yield page.page_number, " ".join(name.split()), reference, tier, notes
            page.close()


def build(path, products):
    rows = []
    rules = {}
    totals = Counter()
    for page, name, reference, tier, notes in read_rows(path):
        totals[tier] += 1
        label = TIERS[tier]
        codes = notes.split("; ") if notes else []
        flags = ("PA", "ST", "QL")
        bits = "".join("1" if k in codes else "0" for k in flags)
        details = []
        if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
            details.append("Strength unspecified")
        # The reference column is not a second covered product. Choosing
        # the brand may add a charge outside the spending limit (page 3).
        if reference:
            details.append(
                "Reference brand may cost extra outside the out-of-pocket limit"
            )
        details.extend(NOTES[k] for k in codes if k not in flags)
        if set(codes).intersection(NOTES):
            label += " · Check restrictions"
        details.append(f"PDF page {page}")
        rule = (label, bits, " · ".join(details))
        rows.append([name, rules.setdefault(rule, len(rules)), ""])
    if tuple(totals[t] for t in TIERS) != (310, 975, 165, 268, 149, 245, 649):
        raise ValueError(totals)
    rows.sort()
    rules = list(rules)
    return {
        "sources": [URL],
        "year": 2027,
        "rows": rows,
        "rules": rules,
        "strengths": matched_strengths(rows, rules, products, {TIERS["1"], TIERS["2"]}),
    }


def add(cache, out, root, mapping):
    docs = json.loads(
        Path(__file__).with_name("national_idaho_sources.json").read_bytes()
    )
    ids = set()
    for file in (root / "data/ID27").glob("*.json"):
        data = json.loads(file.read_bytes())
        for p in data["plans"]:
            if p["issuer"] != "Blue Cross of Idaho":
                continue
            pid = p["id"]
            if (
                data["year"] != 2027
                or "Access" in p["name"]
                or "County rates" not in p["links"]
            ):
                raise ValueError(pid)
            if p["localId"]:
                if p["name"] != "Hometown Southwest Gold 2000" or p["benefits"]:
                    raise ValueError(pid)
            else:
                if (
                    not pid.startswith("61589ID")
                    or docs[pid][0] != p["links"]["Summary of benefits"]
                ):
                    raise ValueError(pid)
                for suffix, variant in p.get("variants", {}).items():
                    if docs[pid + "-" + suffix][0] != variant["summary"]:
                        raise ValueError(pid)
            ids.add(pid)
    if len(ids) != 64 or ids.intersection(mapping):
        raise ValueError("Review Idaho QHP plans")
    path = fetch(cache / "bci.pdf", URL)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review Idaho QHP formulary")
    data = build(path, json.loads((root / "rx/products.json").read_bytes())["products"])
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(ids), key))
    return {key}

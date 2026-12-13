"""Wellpoint Maryland individual exchange Select list, January 2027."""

import hashlib
import json
from collections import Counter

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_pdf_rules import rule
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_pdf_rules import rule
    from national_sbc import fetch

SOURCE = "https://www.wellpoint.com/md/pharmacy/drug-list-formulary"
URL = "https://fm.formularynavigator.com/FBO/143/2027_Select_4_Tier_MD_IND.pdf"
DIGEST = "69cf49d935468b0f5fe085cf0613df87138e339dd8549ca3f18ff420bec2851f"
EXPECTED = {"Tier 1": 1223, "Tier 2": 559, "Tier 3": 322, "Tier 4": 228, "NF": 1}


def read_rows(pdf, stop=78):
    for page in pdf.pages[6:stop]:
        left, right = page.extract_tables()
        for table in (left, right):
            if table[0] != ["Drug Name", "Tier", "Notes"]:
                raise ValueError("Check Select list header")
            for name, tier, notes in table[1:]:
                if not tier and name.startswith("*"):
                    continue
                if not name or tier not in EXPECTED:
                    raise ValueError((page.page_number, name, tier))
                name = " ".join(name.replace("-\n", "-").split())
                codes = " ".join(notes.split()).split("; ")
                label = "Non-formulary" if tier == "NF" else tier
                label, flags, info = rule(name, label, codes)
                if "BE" in codes:
                    label += " · Check benefit"
                page_note = f"PDF page {page.page_number}"
                yield (
                    name,
                    tier,
                    (label, flags, " · ".join(filter(None, [info, page_note]))),
                )
        page.close()


def add(cache, out, root, mapping):
    ids = set()
    for path in (root / "data/MD27").glob("*.json"):
        county = json.loads(path.read_bytes())
        for plan in county["plans"]:
            if plan["id"].startswith("72545MD"):
                if (
                    county["year"] != 2027
                    or plan["issuer"] != "Wellpoint Maryland"
                    or plan["network"] != "Wellpoint Essential"
                ):
                    raise ValueError(plan["id"])
                ids.add(plan["id"])
    if len(ids) != 10 or ids & mapping.keys():
        raise ValueError("Review Wellpoint Maryland roster")
    path = fetch(cache / "wellpoint" / "md.pdf", URL)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review updated Maryland Select list")
    rules, rows, counts = {}, [], Counter()
    with pdfplumber.open(path) as pdf:
        for name, tier, info in read_rows(pdf):
            rows.append([name, rules.setdefault(info, len(rules)), ""])
            counts[tier] += 1
    if counts != EXPECTED:
        raise ValueError(counts)
    rows.sort()
    products = json.loads((root / "rx/products.json").read_bytes())["products"]
    data = {
        "year": 2027,
        "sources": [URL, SOURCE],
        "rules": list(rules),
        "rows": rows,
        "strengths": matched_strengths(
            rows, list(rules), products, set(EXPECTED) - {"NF"}
        ),
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(ids), key))
    return {key}

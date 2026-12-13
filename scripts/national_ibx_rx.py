"""January 2027 IBX Value changes. No inference from the older full list."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_ibx import BASE, URL
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
else:
    from national_ibx import BASE, URL
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch

SOURCE = "https://www.ibx.com/pdfs/resources/for-providers/formularies/ibx-value-formulary-updates-1-2027.pdf"
DIGEST = "5be63d6c39fbf223a2213d220aa35a6ec8bc69ba17c83b61826d291252cb456f"
TIERS = {
    "LCG": "Low-cost generic",
    "G": "Generic",
    "NPD": "Non-preferred",
    "PB": "Preferred brand",
    "NPD/SP*": "Specialty",
    "NF": "Not covered",
    "EXCLUDED": "Not covered",
    "G *requires weight loss benefit*": "Generic · Requires weight loss benefit",
}


def change(name, new, page):
    # Parenthetical brand references and the alternatives column are not
    # additional covered products. Preserve actual brand products by name.
    name = re.sub(r" \(Brand: [^()]+\)$", "", name).replace("®", "").replace("™", "")
    codes, _, limit = new.partition(" (")
    tier, *edits = re.split(r"\s*\+\s*", codes)
    if set(edits) - {"PA", "QL", "MME", "D/S"}:
        raise ValueError(new)
    details = []
    if tier == "NF":
        details.append("Non-formulary · Ask about an exception")
    elif tier == "EXCLUDED":
        details.append("Excluded")
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit|meq|gram|bau)", name, re.IGNORECASE):
        details.append("Strength unspecified")
    if limit:
        details.append(limit.rstrip(")"))
    if "MME" in edits:
        details.append("Opioid dose limit")
    if "D/S" in edits:
        details.append("Days supply limit")
    details.append(f"PDF page {page}")
    flags = ("1" if "PA" in edits else "0") + "0" + ("1" if "QL" in edits else "0")
    if tier in {"G", "LCG"}:
        match = re.fullmatch(
            r"([a-z]+(?: [a-z]+)*) (tab|tablet|cap|capsule) (\d+(?:\.\d+)?(?:mg|mcg)(?:, *\d+(?:\.\d+)?(?:mg|mcg))*)(?: oral)?",
            name,
        )
        if match:
            form = "tablet" if match[2].startswith("t") else "capsule"
            doses = re.sub(r"(\d)(mcg|mg)", r"\1 \2", match[3])
            name = f"{match[1]} oral {form} {doses}"
    return name, (TIERS[tier], flags, " · ".join(details))


def build(path, products):
    rows = []
    rules = {}
    counts = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:27]:
            (table,) = page.extract_tables()
            if table[0][2] != "New Tier and Edit" or table[0][-1] != "Effective\nDate":
                raise ValueError(page.page_number)
            for name, _, new, _, _, _, date in table[1:]:
                if date != "01/01/27":
                    continue
                name, rule = change(
                    " ".join(name.split()), " ".join(new.split()), page.page_number
                )
                counts[rule[0]] += 1
                rows.append([name, rules.setdefault(rule, len(rules)), ""])
            page.close()
    if (
        len(rows) != 254
        or len({r[0] for r in rows}) != 254
        or counts["Not covered"] != 77
    ):
        raise ValueError(counts)
    rows.sort()
    rules = list(rules)
    return {
        "year": 2027,
        "partial": "IBX Value · January 2027 changes only",
        "sources": [SOURCE],
        "rows": rows,
        "rules": rules,
        "strengths": matched_strengths(
            rows, rules, products, {"Low-cost generic", "Generic"}
        ),
    }


def add(cache, out, us, mapping):
    ids = set()
    for file in (us / "data/PA27").glob("*.json"):
        data = json.loads(file.read_bytes())
        for p in data["plans"]:
            if not p.get("ibxPharmacy"):
                continue
            pid = p["id"]
            if data["year"] != 2027 or p["links"][
                "Summary of benefits"
            ] != URL + "#page=" + str(BASE[pid]):
                raise ValueError(pid)
            ids.add(pid)
    if ids != BASE.keys() or ids.intersection(mapping):
        raise ValueError("Review IBX marketplace roster")
    path = fetch(cache / "ibx-changes.pdf", SOURCE)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review IBX Value updates")
    data = build(path, json.loads((us / "rx/products.json").read_bytes())["products"])
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(ids), key))
    return {key}

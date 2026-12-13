"""CareFirst's individual exchange formulary for Maryland and DC."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_ca_rx import product_name
    from .national_sbc import fetch
else:
    from national_ca_rx import product_name
    from national_sbc import fetch

URL = "https://www.member.carefirst.com/carefirst-resources/pdf/exchange-formulary-sum7277-2027.pdf"
DIGEST = "50aae20d082cc4f2254672e6e4b942612a6f74fa7ac2cfdc9667ccf76be36f9d"
BASE = "https://individual.carefirst.com/carefirst-resources/pdf/benefits-comparison-chart-"
MARKETS = {
    "DC": (
        13,
        ("DC27-CF",),
        {BASE + "dc-2027-cds1218.pdf#page=" + page for page in "12"},
    ),
    "MD": (18, ("28137MD", "45532MD", "94084MD"), {BASE + "md-2027-cds1217.pdf"}),
}
TIERS = {
    "Tier 0": "Check $0 eligibility",
    "Tier 1": "Generic",
    "Tier 2": "Preferred brand",
    "Tier 3": "Non-preferred brand",
    "Tier 4": "Preferred specialty",
    "Tier 5": "Non-preferred specialty",
    "M": "Medical benefit only",
}


def extract(path):
    with pdfplumber.open(path) as pdf:
        diabetes = False
        for page in pdf.pages[2:176]:
            table, *extra = page.extract_tables()
            if table[0][:4] != [
                "",
                "Drug Name",
                "Drug Tier",
                "Requirements/Limits",
            ] or any(
                len(t) != 1 or not t[0][0].startswith("M - Covered") for t in extra
            ):
                raise ValueError(page.page_number)
            for heading, name, tier, limits, *_ in table[1:]:
                if heading and name is None and tier is None:
                    if not heading.startswith("M - Covered"):
                        diabetes = heading.startswith("ANTIDIABETICS")
                    continue
                if heading or not name or tier not in TIERS:
                    raise ValueError((page.page_number, name, tier))
                yield (
                    page.page_number,
                    diabetes,
                    " ".join(name.split()),
                    tier,
                    " ".join(limits.replace("-\n", "-").split()),
                )
            page.close()


def rule(page, diabetes, name, tier, note):
    label = tier + " · " + TIERS[tier] if tier != "M" else TIERS[tier]
    pa = "1" if re.search(r"\bPA\b(?!\*)", note) else "?" if "PA**" in note else "0"
    flags = "".join("1" if re.search(rf"\b{k}\b", note) else "0" for k in ("ST", "QL"))
    details = []
    if "PA applies for members age" in note:
        pa = "?"
        details.append("Age-based preapproval")
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
        details.append("Strength unspecified")
    if note and note != "M":
        details.append(note.replace("PA**", "Preapproval if step not met"))
    # Selected diabetes drugs have additional plan-specific waivers.
    if diabetes and tier in ("Tier 1", "Tier 2"):
        details.append("Check for diabetes cost exceptions")
        label += " · Check eligibility"
    elif "$0" in note or "subject to your" in note or "Covered for age" in note:
        label += " · Check eligibility"
    details.append(f"PDF page {page}")
    return label, pa + flags, " · ".join(details)


def add(cache, out, root, mapping):
    plans = {}
    for state, (count, prefixes, charts) in MARKETS.items():
        ids = set()
        for path in (root / "data" / (state + "27")).glob("*.json"):
            data = json.loads(path.read_bytes())
            for p in data["plans"]:
                if p["issuer"] != "CareFirst BlueCross BlueShield":
                    continue
                if (
                    data["year"] != 2027
                    or not p["id"].startswith(prefixes)
                    or p["links"]["Plan comparison"] not in charts
                ):
                    raise ValueError(p["id"])
                ids.add(p["id"])
        if len(ids) != count or ids.intersection(mapping[state]):
            raise ValueError("Review CareFirst roster " + state)
        plans[state] = sorted(ids)
    path = fetch(cache / "cf.pdf", URL)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review changed CareFirst formulary")
    codes = {}
    for code, (product, _, _) in json.loads((root / "rx/products.json").read_bytes())[
        "products"
    ].items():
        codes[product] = code if product not in codes else ""
    rows = []
    rules = {}
    totals = Counter()
    for page, diabetes, name, tier, note in extract(path):
        totals[tier] += 1
        entry = rule(page, diabetes, name, tier, note)
        code = (
            codes.get(product_name(name), "") if entry[0] == "Tier 1 · Generic" else ""
        )
        rows.append([name, rules.setdefault(entry, len(rules)), code])
    if tuple(totals[k] for k in TIERS) != (465, 2229, 313, 295, 476, 28, 294):
        raise ValueError(totals)
    data = {"sources": [URL], "year": 2027, "rows": sorted(rows), "rules": list(rules)}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    for state, ids in plans.items():
        mapping[state].update(dict.fromkeys(ids, key))
    return {key}

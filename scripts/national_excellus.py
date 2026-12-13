"""Excellus 2027 individual exchange benefits and pharmacy directory."""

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

LIST = "https://fm.formularynavigator.com/FBO/251/Excellus_2027_Individual_and_Family_Qualified_Health_Plans_and_Small_Business_Health_PlansFormulary_Guide_2981_v27.pdf"
DIGEST = "8a2ca40641a60cbe18848905720ef80e362fcb2469e927c86ec44e91bbfc1620"
BASE = "https://www.excellusbcbs.com/plans/individual/"
# 2027 on-exchange filing p.17, cross-checked against the issuer comparison.
# Match the design plus both thresholds. Do not transfer to reduced variants.
DESIGNS = {
    "Bronze Secure Plus 3": (12000, 12000, "0 0 0", True),
    "Bronze Select": (6500, 8500, "10 40% 50%", True),
    "Silver Select": (3600, 8600, "10 45 90", True),
    "Silver Select 2": (4500, 8000, "10 45 90", True),
    "Gold Select": (1500, 9500, "10 35 70", False),
    "Platinum Select": (0, 6500, "10 35 70", False),
    "Bassett Preferred Silver": (3500, 10500, "10 45 90", False),
    "Bassett Preferred Gold": (1100, 9500, "5 35 70", False),
}


def attach(plan):
    links = plan["links"]
    links["Drug list"] = LIST
    links["Excellus plan comparison"] = BASE + "compare/offerings"
    if plan["nyStandard"]:
        return
    name = plan["name"].split(" · ")[1]
    ded, limit, charges, after = DESIGNS[name]
    if plan["ded"] != [ded] or plan["max"] != [limit]:
        raise ValueError(plan["id"])
    links["Plan details"] = BASE + name.lower().replace(" preferred", "").replace(
        " ", "-"
    )
    b = plan["benefits"]
    for i, amount in enumerate(charges.split(), 1):
        charge = (
            "No Charge" if amount == "0" else amount if "%" in amount else "$" + amount
        )
        b[f"Tier {i} drugs"] = charge + (" after deductible" if after else "")
    if name == "Bronze Secure Plus 3":
        plan["freeVisits"] = {"Primary care": 3}
    if name in ("Silver Select", "Silver Select 2"):
        plan["hsa"] = True
    if name == "Gold Select":
        plan["beforeDeductibleVisits"] = 3
        for service in ("Primary care", "Specialist"):
            b[service] += " after deductible"


def extract(path):
    with pdfplumber.open(path) as doc:
        for page in doc.pages[4:129]:
            (table,) = page.extract_tables()
            if table[0] != ["Product Description", "Tier", "Limits/Restrictions/Notes"]:
                raise ValueError(page.page_number)
            for name, tier, notes in table[1:]:
                if not tier and not notes and name.isupper():
                    continue
                yield (
                    page.page_number,
                    " ".join(name.replace("-\n", "-").split()),
                    tier,
                    " ".join(notes.split()),
                )
            page.close()


def rule(page, name, tier, notes):
    codes = notes.split("; ")
    flags = "".join("1" if c in codes else "0" for c in ("PA", "ST", "QL"))
    detail = []
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
        detail.append("Strength unspecified")
    label = "Tier " + tier
    for c in codes:
        if c in ("", "PA", "ST", "QL"):
            continue
        if c.startswith("Covered in full"):
            label += " · Check waiver"
            detail.append(c)
        elif c == "PV":
            label += " · Preventive list"
            detail.append("Check deductible exception")
        elif c == "MS":
            detail.append("Participating specialty pharmacy required")
        elif c == "S":
            detail.append("Specialty drug")
        else:
            raise ValueError(c)
    detail.append(f"PDF page {page}")
    return label, flags, " · ".join(detail)


def add(cache, out, us, mapping):
    roster = {
        p["id"]
        for path in (us / "data/NY27").glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
        if p["issuer"] == "Excellus" and p["links"].get("Drug list") == LIST
    }
    if (
        len(roster) != 45
        or roster.intersection(mapping)
        or not all(pid.startswith("78124NY") for pid in roster)
    ):
        raise ValueError("Review Excellus plan matches")
    path = fetch(cache / "excellus-2027.pdf", LIST)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review changed Excellus formulary")
    rules = {}
    rows = []
    tiers = Counter()
    for page, name, tier, notes in extract(path):
        tiers[tier] += 1
        rows.append(
            [name, rules.setdefault(rule(page, name, tier, notes), len(rules)), ""]
        )
    if tiers != {"0": 248, "1": 1431, "2": 415, "3": 2757}:
        raise ValueError(tiers)
    rows.sort()
    products = json.loads((us / "rx/products.json").read_bytes())["products"]
    strengths = matched_strengths(
        rows, list(rules), products, {"Tier 1", "Tier 2", "Tier 3"}
    )
    data = {
        "year": 2027,
        "sources": [LIST],
        "rules": list(rules),
        "rows": rows,
        "strengths": strengths,
    }
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(roster), key))
    return {key}

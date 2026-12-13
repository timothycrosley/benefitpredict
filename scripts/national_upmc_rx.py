"""2027 UPMC Advantage Choice, the formulary named in the individual guide."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
    from .national_upmc import CATEGORIES, FORMULARY, GUIDE
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch
    from national_upmc import CATEGORIES, FORMULARY, GUIDE

DIGEST = "6f7af7fd78a3376443898aed7d5ec1dc0f3338f161ca03e7776b6ed5bfed6b9a"
TIERS = dict(zip(("SG", "PG", "PBG", "NP", "SP"), CATEGORIES, strict=True))
NOTES = {
    "LA": "Limited pharmacy availability",
    "OC": "Confirm special oral chemotherapy costs",
    "ACA": "May cost $0 if preventive criteria are met",
}


def rule(page, name, tier, limits):
    label = TIERS[tier]
    flags = dict.fromkeys(("PA", "ST", "QL"), "0")
    details = []
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit|meq|gram)", name, re.IGNORECASE):
        details.append("Strength unspecified")
    if tier == "SP":
        details.append("Check designated specialty pharmacy · 30-day supply limit")
    special = False
    for token in " ".join(limits.split()).split("; "):
        if not token:
            continue
        if token in flags:
            flags[token] = "1"
        elif m := re.fullmatch(r"(PA|ST) ([<>]) (\d+) years of age", token):
            flags[m[1]] = "?"
            when = "under" if m[2] == "<" else "over"
            if m[1] == "PA":
                details[:0] = [
                    "Age-based preapproval",
                    f"Preapproval {when} age {m[3]}",
                ]
            else:
                details.append(f"Step therapy {when} age {m[3]}")
        else:
            details.append(NOTES[token])
            special |= token in ("ACA", "OC")
    if special:
        label += " · Check special pricing"
    details.append(f"PDF page {page}")
    return label, "".join(flags.values()), " · ".join(details)


def build(path, products):
    rows = []
    rules = {}
    counts = Counter()
    blanks = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[9:99]:
            (table,) = page.extract_tables()
            if table[0] != ["Drug Name", "Drug Tier", "Requirements / Limits"]:
                raise ValueError(page.page_number)
            for name, tier, limits in table[1:]:
                if tier is None and limits is None:
                    continue
                if name == tier == limits == "":
                    blanks.append(page.page_number)
                    continue
                name = " ".join(name.replace("-\n", "-").split())
                entry = rule(page.page_number, name, tier, limits)
                counts[tier] += 1
                rows.append([name, rules.setdefault(entry, len(rules)), ""])
            page.close()
    if counts != {"SG": 30, "PG": 955, "PBG": 355, "NP": 630, "SP": 636} or blanks != [
        18,
        61,
    ]:
        raise ValueError((counts, blanks))
    rows.sort()
    rules = list(rules)
    return {
        "year": 2027,
        "sources": [FORMULARY],
        "rows": rows,
        "rules": rules,
        "strengths": matched_strengths(
            rows, rules, products, {rule[0] for rule in rules}
        ),
    }


def add(cache, out, us, mapping):
    ids = set()
    for file in (us / "data/PA27").glob("*.json"):
        data = json.loads(file.read_bytes())
        for plan in data["plans"]:
            if not plan["issuer"].startswith("UPMC"):
                continue
            pid = plan["id"]
            if (
                data["year"] != 2027
                or not pid.startswith(("16481PA", "52899PA"))
                or plan["links"].get("UPMC plan guide") != GUIDE
                or plan["links"].get("Drug list") != FORMULARY
            ):
                raise ValueError(pid)
            for p in (plan, *plan.get("variants", {}).values()):
                if plan["metal"] != "Catastrophic" and not all(
                    c + " drugs" in p["benefits"] for c in CATEGORIES
                ):
                    raise ValueError(pid)
            ids.add(pid)
    if len(ids) != 56 or ids.intersection(mapping):
        raise ValueError("Review UPMC plan roster")
    path = fetch(cache / "upmc.pdf", FORMULARY)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review revised UPMC formulary")
    data = build(path, json.loads((us / "rx/products.json").read_bytes())["products"])
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(ids), key))
    return {key}

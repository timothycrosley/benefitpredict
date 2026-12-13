"""2027 Pennsylvania Jefferson Marketplace plans and six-tier pharmacy benefits."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_drug_labels import labels
    from .national_geisinger import products
    from .national_jefferson import BASE
    from .national_sbc import fetch
else:
    from national_drug_labels import labels
    from national_geisinger import products
    from national_jefferson import BASE
    from national_sbc import fetch

FORMULARY = "https://www.jeffersonhealthplans.com/content/dam/jeffersonhealthplans/documents/formularies/ifp/ifp-jhp-formulary-2027-11.01.2026.PDF"
DIGEST = "91344f5d1fb9504f6cc09985b81b60afe7f9433757c1466edb8267ff1bed4724"


# The tier column has a horizontal rule at each row boundary. Colored
# section headers and restriction icons can interrupt the surrounding text.
def extract(path):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[5:132]:
            words = page.extract_words()
            ends = sorted(
                [
                    r["top"]
                    for r in page.lines
                    if 356 < r["x0"] < 358 and 408 < r["x1"] < 409
                ]
            )
            headers = [r["bottom"] for r in page.rects]
            last = 0
            for end in ends:
                start = max([last] + [y for y in headers if y < end - 1])
                row = [w for w in words if start < (w["top"] + w["bottom"]) / 2 < end]

                def cell(a, b, row=row):
                    return " ".join(w["text"] for w in row if a <= w["x0"] < b)

                badges = [
                    r
                    for r in page.curves
                    if r["x0"] > 408 and start < (r["top"] + r["bottom"]) / 2 < end
                ]
                codes = [
                    "".join(
                        w["text"]
                        for w in row
                        if r["x0"] < w["x0"] < r["x1"]
                        and r["top"] < (w["top"] + w["bottom"]) / 2 < r["bottom"]
                    )
                    for r in badges
                ]
                yield [
                    page.page_number,
                    cell(0, 357),
                    cell(357, 408),
                    cell(408, 600),
                    codes,
                ]
                last = end
            count = sum(357 < w["x0"] < 408 and w["text"].isdigit() for w in words)
            if count != len(ends):
                raise ValueError((page.page_number, count, len(ends)))
            page.close()


def rule(label, tier, note, codes, page):
    if Counter(re.findall(r"\b(?:QLC|PA|QL|ST|C)\b", note)) != Counter(codes):
        raise ValueError(note)
    detail = re.sub(r"\b(?:C|QLC|PA|ST)\b ?", "", note).replace("QL ", "Limit ").strip()
    prior = "1" if "PA" in codes else "0"
    if prior == "1" and "age " in detail:
        prior = "?"
        detail = "Age-based preapproval · " + detail
    flags = (
        prior
        + ("1" if "ST" in codes else "0")
        + ("1" if {"QL", "QLC"}.intersection(codes) else "0")
    )
    title = [
        "Preventive",
        "Preferred generic",
        "Generic",
        "Preferred brand",
        "Non-preferred brand" if label[0].isupper() else "Non-preferred generic",
        "Specialty",
    ][int(tier)]
    parts = [] if re.search(r"\d", label) else ["Strength unspecified"]
    if detail:
        parts.append(detail)
    parts.append(f"PDF page {page}")
    return f"Tier {tier} · {title}", flags, " · ".join(parts)


def parse(path, ids):
    rows = []
    rules = {}
    tiers = Counter()
    badges = Counter()
    for page, name, tier, note, codes in extract(path):
        tiers[tier] += 1
        badges.update(codes)
        for label, code in products(name, ids):
            entry = rule(label, tier, note, codes, page)
            rows.append([label, rules.setdefault(entry, len(rules)), code])
    if tiers != dict(
        zip("012345", [354, 138, 1085, 290, 192, 312], strict=True)
    ) or badges != {"QL": 775, "PA": 456, "C": 87, "QLC": 36, "ST": 31}:
        raise ValueError((tiers, badges))
    return {
        "year": 2027,
        "sources": [FORMULARY],
        "rows": sorted(rows),
        "rules": list(rules),
    }


def add(cache, out, us, mapping):
    plans = set()
    for path in (us / "data/PA27").glob("*.json"):
        for p in json.loads(path.read_bytes())["plans"]:
            if not p["id"].startswith(("19702PA", "93909PA")):
                continue
            if not p["links"].get("Summary of benefits", "").startswith(BASE):
                raise ValueError(p["id"])
            plans.add(p["id"])
    if len(plans) != 16 or plans.intersection(mapping):
        raise ValueError("Review Jefferson marketplace plans")
    path = fetch(cache / "jefferson.pdf", FORMULARY)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review revised Jefferson Marketplace formulary")
    data = parse(
        path,
        labels(
            cache.parent / "rxnorm.zip",
            json.loads((us / "rx/products.json").read_bytes()),
        ),
    )
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(plans), key))
    return {key}

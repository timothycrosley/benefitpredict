"""Read state-specific MVP individual formularies, preserving restrictions and page numbers."""

import hashlib
import json
import re
from collections import Counter, defaultdict

import pdfplumber

if __package__:
    from .national_ca_rx import product_name
    from .national_sbc import fetch
else:
    from national_ca_rx import product_name
    from national_sbc import fetch

BASE = "https://www.mvphealthcare.com/-/media/project/mvp/healthcare/documents/formularies/2027/"
LISTS = {
    "VT": (
        "vermont",
        "fa90cfdccae8e94c2dac8b4882d205383f7797ab7e5eac0fd397dc81e7971c0b",
        250,
        (1947, 1744, 4524),
        13,
    ),
    "NY": (
        "new-york-state",
        "1830c0edd63d2666e75213c5593b3ad5b064b5b753dd8fb589276c1f35b1b24b",
        251,
        (2020, 1762, 4403),
        21,
    ),
}
NOTES = {
    "NM": "No mail order",
    "AGE": "Age limit",
    "DC": "Diabetic copay",
    "LD": "Limited distribution",
    "OC": "Oral chemotherapy copay",
    "OTC": "Over the counter",
    "SC": "Specialty copay",
    "SP": "Specialty",
}


def rule(page, name, tier, note):
    tokens = set(re.findall(r"\b[A-Z]{2,}\b", note))
    flags = "".join("1" if t in tokens else "0" for t in ("PA", "ST", "QL"))
    if tokens - {"PA", "ST", "QL"} - NOTES.keys():
        raise ValueError(note)
    label = "Tier " + tier
    if tokens & {"DC", "SC", "OC", "SP", "AGE", "OTC"}:
        label += " · Check benefit"
    details = []
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
        details.append("Strength unspecified")
    if note:
        details.append(re.sub(r"\b[A-Z]{2,}\b", lambda m: NOTES.get(m[0], m[0]), note))
    details.append(f"PDF page {page}")
    return label, flags, " · ".join(details)


def extract(path, last):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[17:last]:
            table = page.extract_table()
            if not table or table[0][:4] != [
                "",
                "Drug Name",
                "Drug Tier",
                "Requirements/Limits",
            ]:
                raise ValueError(page.page_number)
            for heading, name, tier, note, *extra in table[1:]:
                if tier is None and name is None:
                    continue
                if heading or any(extra) or not name or tier not in {"1", "2", "3"}:
                    raise ValueError((page.page_number, name, tier))
                yield (
                    page.page_number,
                    " ".join(name.split()),
                    tier,
                    " ".join(note.split()),
                )
            page.close()


def add(cache, out, us, mapping):
    products = defaultdict(list)
    for code, (name, _, unit) in json.loads((us / "rx/products.json").read_bytes())[
        "products"
    ].items():
        if unit in ("tablet", "capsule"):
            products[name].append(code)
    files = set()
    for state, (slug, digest, last, counts, expected) in LISTS.items():
        roster = {
            p["id"]
            for f in (us / "data" / (state + "27")).glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["issuer"] == "MVP Health Care"
        }
        if (
            len(roster) != expected
            or roster.intersection(mapping[state])
            or not all(
                pid.startswith("56184NY" if state == "NY" else "VT27-")
                for pid in roster
            )
        ):
            raise ValueError(f"Review MVP {state} plans")
        url = BASE + slug + "-small-group-individual-family-plan-formulary.pdf"
        path = fetch(cache / f"mvp-{state}-2027.pdf", url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Review updated MVP {state} list")
        tiers = Counter()
        rules = {}
        rows = []
        for page, name, tier, note in extract(path, last):
            tiers[tier] += 1
            key = rule(page, name, tier, note)
            matches = products.get(product_name(name), [])
            rows.append(
                [
                    name,
                    rules.setdefault(key, len(rules)),
                    matches[0] if len(matches) == 1 else "",
                ]
            )
        if tiers != dict(zip("123", counts, strict=True)):
            raise ValueError(tiers)
        data = {
            "year": 2027,
            "sources": [url],
            "rules": list(rules),
            "rows": sorted(rows),
        }
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        mapping[state].update(dict.fromkeys(sorted(roster), key))
        files.add(key)
    return files

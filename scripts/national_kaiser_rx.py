"""Reviewed Kaiser marketplace drug lists for CO, GA and the Mid-Atlantic region."""

import hashlib
import json
import re
from pathlib import Path

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

BASE = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/formularies/"
DOCUMENTS = {
    "ga": (
        BASE + "ga/five-tier-formulary-benefit-ga-en-2027.pdf",
        "b3be37f83f973869a8ccb30902222090a76b7fa83255b5e61ef277f8409b4eb4",
        range(5, 62),
        2181,
    ),
    "mas": (
        BASE + "mas/marketplace-formulary-mas-en.pdf",
        "038e7d3ecfd36d239204d91bdf093e6e100b5da2f9c4f251d1b2da527925645b",
        range(4, 44),
        1911,
    ),
    "co27": (
        BASE + "co/marketplace-formulary-co-en-2027.pdf",
        "29697d2ba2265e1c909b5a32831b59aac075e687a10252cef4a0b3bd1e42b892",
        range(8, 130),
        2453,
    ),
    "co": (
        BASE + "co/marketplace-formulary-co-en-2026.pdf",
        "6ce97cb946439fdff407c60fe5469229725608a26540e0835d908f6a3bf35008",
        range(8, 130),
        2451,
    ),
}
# The MAS cover expressly includes both years. CO has a separate 2026 publication.
MARKETS = {
    "89942GA": ("ga", {2027: 24}),
    "90296MD": ("mas", {2026: 11, 2027: 10}),
    "94506DC": ("mas", {2026: 14, 2027: 11}),
    "95185VA": ("mas", {2026: 13}),
    "21032CO": ("co", {2026: 29, 2027: 29}),
}
MAS_TIERS = {
    "1": "Tier 1 (preferred generic)",
    "2": "Tier 2 (preferred brand or higher-cost generic)",
    "3": "Tier 3 (non-preferred)",
    "4": "Tier 4 (specialty)",
    "MSD": "Medical service drug",
    "PREV": "Check preventive benefit",
}
CO_TIERS = {
    "Tier 1": "preventive",
    "Tier 2": "preferred generic",
    "Tier 3": "preferred brand",
    "Tier 4": "non-preferred",
    "Tier 5": "specialty",
    "Tier 6": "medical office",
    "Tier 7": "diabetic supplies",
}
NOTES = {
    "ACA": "Check preventive benefit",
    "AGE": "Age limit",
    "CONDITIONAL PA": "Preapproval may depend on diagnosis",
    "PA": "",
    "QL": "",
    "ST": "",
    "LD": "Limited distribution",
    "OC": "Oral chemotherapy",
    "HC": "Higher cost",
    "PREV": "Check preventive benefit",
    "MB": "MB (check medical benefit)",
    "MO": "Maintenance medication",
    "DS": "Days’ supply limit",
    "Age": "Age limit",
    "PR:": "Prescriber restriction",
    "RB": "Benefit restriction",
}


def document_key(region, year):
    return "co27" if region == "co" and year == 2027 else region


def rule(region, tier, limits, name):
    # Preserve joint entries. A drug name can span several strengths, tiers
    # and medical benefits without assigning one tier to every formulation.
    mas = region == "mas"
    if mas:
        label = " / ".join(MAS_TIERS[t] for t in tier.split(", "))
    elif region == "ga":
        label = " / ".join(
            f"Tier {t} ({CO_TIERS['Tier ' + t]})" for t in tier.split(", ")
        )
    elif region == "co27":
        label = {
            "PV": "PV (preventive)",
            "Generic": "Generic (preferred generic)",
            "Brand": "Brand (preferred brand)",
            "Specialty": "Specialty",
            "MSD": "MSD (medical office)",
            "DM": "DM (diabetic supplies)",
        }[tier]
    else:
        label = f"{tier} ({CO_TIERS[tier]})"
    parts = limits.split(", " if not region.startswith("co") else "; ")
    flags = "".join("1" if token in parts else "0" for token in ("PA", "ST", "QL"))
    notes = []
    if "CONDITIONAL PA" in parts or "SUBMIT A PA REQUEST" in limits:
        flags = "?" + flags[1:]
    if not region.startswith("co") or not re.search(r"\d", name):
        notes.append("Strength unspecified")
    for item in parts:
        note = NOTES.get(item, item)
        if note:
            notes.append(note)
    return label, flags, " · ".join(notes)


def entries(table, region):
    if region == "ga":
        if [v for v in table[0] if v] != [
            "Category/ Drug Name",
            "Tier Level",
            "Restrictions",
        ]:
            raise ValueError(table[0])
        for row in table[1:]:
            cells = [v for v in row if v]
            if len(cells) > 1:
                name, tier, *limits = cells
                yield name, tier, " ".join(limits)
    else:
        if table[0][1] != "Drug Tier":
            raise ValueError(table[0])
        yield from table[1:]


def matched_strengths(rows, rules, products, tiers=("Generic (preferred generic)",)):
    # Only single-ingredient generics with explicit strengths. No brand,
    # salt, release duration, combination or unit substitutions.
    ids = {}
    for code, (name, _, unit) in products.items():
        if unit in {"tablet", "capsule"}:
            ids.setdefault(name.lower(), []).append(code)
    strengths = {}
    for i, (name, rule_id, _) in enumerate(rows):
        if rules[rule_id][0] not in tiers:
            continue
        match = re.fullmatch(
            r"([a-z]+(?: [a-z]+)*) oral (tablet|capsule)(,delayed release \(dr/ec\))? "
            r"(\d+(?:\.\d+)? (?:mg|mcg)(?:, \d+(?:\.\d+)? (?:mg|mcg))*)",
            name,
        )
        if not match:
            continue
        ingredient, form, delayed, doses = match.groups()
        release = "delayed release " if delayed else ""
        options = []
        for dose in doses.split(", "):
            label = f"{ingredient} {dose} {release}oral {form}"
            codes = ids.get(label, [])
            raw = name.removesuffix(doses) + dose
            options.append([raw, codes[0] if len(codes) == 1 else ""])
        if any(code for _, code in options):
            strengths[i] = options
    return strengths


def read_list(cache, region):
    url, digest, pages, expected = DOCUMENTS[region]
    path = fetch(cache / "kaiser" / f"{region}.pdf", url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review updated Kaiser formulary " + url)
    rows = []
    rules = {}
    with pdfplumber.open(path, pages=pages) as doc:
        for page in doc.pages:
            tables = page.extract_tables()
            if len(tables) != (
                1 if not region.startswith("co") or page.page_number == 129 else 2
            ):
                raise ValueError(f"Unexpected tables on page {page.page_number}")
            for table in tables:
                for name, tier, limits in entries(table, region):
                    if not tier:
                        continue  # section heading
                    name = " ".join(name.split())
                    limits = (
                        " ".join(limits.split())
                        .replace("PREVENTIO N", "PREVENTION")
                        .replace("CARDIOVAS CULAR", "CARDIOVASCULAR")
                        .replace("MEDICATION S", "MEDICATIONS")
                        .replace("NEEDLEGUA RD", "NEEDLEGUARD")
                    )
                    ref = rules.setdefault(rule(region, tier, limits, name), len(rules))
                    # No inferred RxNorm IDs from names or combined strengths.
                    rows.append([name, ref, ""])
            page.close()
    if len(rows) != expected:
        raise ValueError(f"Review {region} drug counts {len(rows)}")
    data = {"sources": [url], "rules": list(rules), "rows": sorted(rows)}
    if region == "co27":
        products = json.loads(
            (
                Path(__file__).resolve().parents[1] / "site/us/rx/products.json"
            ).read_bytes()
        )
        data["strengths"] = matched_strengths(
            data["rows"], data["rules"], products["products"]
        )
    return data


def add(cache, out, plans, mapping, supplement):
    files = {}
    for prefix, (region, counts) in MARKETS.items():
        year = 2027 if supplement else 2026
        if year not in counts:
            continue
        selected = [
            pid for pid, y in plans.items() if y == year and pid.startswith(prefix)
        ]
        if len(selected) != counts[year]:
            raise ValueError(f"Review Kaiser {prefix} {year} marketplace plan IDs")
        region = document_key(region, year)
        if region not in files:
            data = (
                json.dumps(
                    {"year": year, **read_list(cache, region)},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                + "\n"
            )
            key = hashlib.sha256(data.encode()).hexdigest()[:16]
            (out / f"{key}.json").write_text(data)
            files[region] = key
        for pid in selected:
            state = pid[5:7]
            if pid in mapping[state]:
                raise ValueError(f"Review duplicate formulary for {pid}")
            mapping[state][pid] = files[region]
    return set(files.values())

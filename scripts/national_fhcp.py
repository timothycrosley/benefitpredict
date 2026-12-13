"""Florida Health Care Plans 2027 exchange formularies and preferred retail prices."""

import hashlib
import json
import re
from pathlib import Path

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch

# Each reviewed SBC supplies its own formulary and prices in tier order from
# tier 2. A trailing d means the deductible applies. Tier 1 depends on eligibility.
SUMMARIES = json.loads(Path(__file__).with_suffix(".json").read_bytes())
BASE = "https://fm.formularynavigator.com/FBO/126/2027_QHP_"
SBC = "https://www.fhcp.com/documents/ISBC/2027/"
LISTS = {
    "Formulary": (
        85,
        1732,
        "73e2815c1e7a0afd473db8bc9f9f8e0e2f5ed130dabab667d1e96232ad6b0229",
    ),
    "Standard_Formulary": (
        86,
        1735,
        "51d5f446f07c0c20479461844d819d7b1bc985dc26226e258f6b803b00d908d9",
    ),
    "NS": (
        85,
        1734,
        "9c037c5d137a520168f45ec7d88fcc1539e256de6b873e405437f86223753392",
    ),
}
# The federal links for 1340 and both 1211s are reversed. The SBC and
# insurer's formulary cover pages identify NS as the 1340-only list.
FILED = {"56503FL3480008": "Formulary", "56503FL3480011": "NS", "56503FL3490011": "NS"}
NOTES = {
    "RO": "Retail only",
    "DL": "31-day dispensing limit",
    "SP": "Specialty pharmacy only",
    "SH": "Check HIV drug cost protections",
    "PrEP": "Check PrEP waiver",
    "FHCP Specialty": "FHCP specialty pharmacy",
    "(Prescription Required)": "Prescription required",
}


def document(cache, url, digest):
    path = fetch(cache / url.split("/")[-1], url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review updated FHCP document " + url)
    return path


def rule(page, name, tier, text):
    codes = text.split("; ")
    flags = "".join("1" if k in codes else "0" for k in ("PA", "ST"))
    flags += "1" if any(c.startswith("QL (") for c in codes) else "0"
    details = []
    if not re.search(r"\d\s*(?:mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
        details.append("Strength unspecified")
    if tier == "Tier 1":
        details.append("Confirm preventive eligibility and prescription requirements")
    if any(k in codes for k in ("PA", "ST", "FHCP")):
        details.append("FHCP pharmacy required")
    for c in codes:
        if c in ("PA", "ST", "RM", "FHCP", ""):
            continue
        if c.startswith("QL ("):
            details.append(c[4:-1])
        elif c.startswith("AL ("):
            details.append("Age limit " + c[4:-1])
        else:
            details.append(NOTES.get(c, c))
    if any(c in codes for c in ("SH", "PrEP")) or "For PrEP" in text:
        tier += " · Check exception"
    details.append(f"PDF page {page}")
    return tier, flags, " · ".join(details)


def formulary(cache, key, products):
    last, count, digest = LISTS[key]
    url = BASE + key + ".pdf"
    rules = {}
    rows = []
    with pdfplumber.open(document(cache, url, digest)) as pdf:
        for page in pdf.pages[12:last]:
            (table,) = page.extract_tables()
            if table[0] != ["Drug Name", "Drug Tier", "Requirements/Limits"]:
                raise ValueError(page.page_number)
            for name, tier, notes in table[1:]:
                if not tier and not notes:
                    continue
                if not re.fullmatch(
                    "Tier [1-5]" if key == "Standard_Formulary" else "Tier [1-7]", tier
                ):
                    raise ValueError(tier)
                name = " ".join(name.replace("-\n", "-").split())
                ref = rule(page.page_number, name, tier, " ".join(notes.split()))
                rows.append([name, rules.setdefault(ref, len(rules)), ""])
            page.close()
    if len(rows) != count:
        raise ValueError((key, len(rows)))
    rows.sort()
    # Match only generic tiers with explicit oral forms and strengths.
    # DailyMed 03dea010-4bae-43ab-893e-9bbddb58062d confirms pantoprazole
    # sodium tablets are labeled in equivalent mg of pantoprazole.
    canonical = []
    for name, idx, code in rows:
        label = name.lower().replace(
            "pantoprazole sodium oral tablet delayed release ",
            "pantoprazole oral tablet,delayed release (dr/ec) ",
        )
        canonical.append([label, idx, code])
    generic = {"Tier 2"} if key == "Standard_Formulary" else {"Tier 2", "Tier 3"}
    strengths = matched_strengths(canonical, list(rules), products, generic)
    return {
        "year": 2027,
        "sources": [url],
        "rows": rows,
        "rules": list(rules),
        "strengths": strengths,
    }


def price(value):
    amount = value.removesuffix("d")
    charge = "No Charge" if amount == "0" else amount if "%" in amount else "$" + amount
    return charge + (" after deductible" if value.endswith("d") else "")


def schedules(cache, root):
    schedules = {}
    for path in (root / "data/FL").glob("*.json"):
        county = json.loads(path.read_bytes())
        for plan in county["plans"]:
            pid = plan["id"]
            if not pid.startswith("56503FL"):
                continue
            for suffix, target in {"01": plan, **plan.get("variants", {})}.items():
                variant = pid + "-" + suffix
                digest, key, fees = SUMMARIES[variant]
                url = (
                    plan["links"]["Summary of benefits"]
                    if suffix == "01"
                    else target["summary"]
                )
                filed = BASE + FILED.get(pid, key) + ".pdf"
                if (
                    county["year"] != 2027
                    or url != SBC + variant + ".pdf"
                    or plan["links"]["Drug list"] != filed
                    or key != SUMMARIES[pid + "-01"][1]
                ):
                    raise ValueError("Review FHCP links for " + variant)
                if variant in schedules:
                    continue
                document(cache, url, digest)
                charges = [None, *map(price, fees.split())]
                if len(charges) != (5 if key == "Standard_Formulary" else 7):
                    raise ValueError(variant)
                schedules[variant] = {
                    "url": url,
                    "fhcp": BASE + key + ".pdf",
                    "filed": filed,
                    "charges": charges,
                }
    if schedules.keys() != SUMMARIES.keys():
        raise ValueError("Review FHCP variants")
    return schedules


def add(cache, out, root, mapping):
    cache = cache / "fhcp"
    records = schedules(cache, root)
    products = json.loads((root / "rx/products.json").read_bytes())["products"]
    files = {}
    for key in LISTS:
        data = formulary(cache, key, products)
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        digest = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (digest + ".json")).write_text(raw)
        files[data["sources"][0]] = digest
    for variant, record in sorted(records.items()):
        if variant.endswith("-01"):
            pid = variant[:-3]
            if pid in mapping:
                raise ValueError("Duplicate FHCP match " + pid)
            mapping[pid] = files[record["fhcp"]]
    (out / "retail").mkdir(exist_ok=True)
    (out / "retail/FL2027.json").write_text(
        json.dumps(records, sort_keys=True, separators=(",", ":")) + "\n"
    )
    return set(files.values())

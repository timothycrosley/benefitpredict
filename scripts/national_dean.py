"""Wisconsin Prime lists. The two networks under issuer 38345 differ by drug."""

import hashlib
import json
import re
import subprocess
from collections import Counter

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_medica import TIERS
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_medica import TIERS
    from national_sbc import fetch

LISTS = {
    "DeanCare": (
        ("38345WI001", "38345WI008"),
        16,
        "https://www.deancare.com/mediafiles/deancare.com/medialibrary/formulary/dean-2027-prime-4-tier-formulary.pdf",
        "b9ae95c6d1d07d2505d423971c58e3583104fe67b88d267d8edb1000eef19e7d",
        (163, 876, 701, 167, 382, 4, 2541, 180),
    ),
    "Prevea360": (
        ("38345WI024",),
        9,
        "https://www.prevea360.com/mediafiles/prevea360.com/formulary/2027-prime-4-tier-formulary.pdf",
        "415c85e21bf173800d8b0a41c2e7068c7d1bd2a6edc087fdc8d0bb166429be7a",
        (163, 876, 700, 168, 382, 4, 2539, 180),
    ),
}
LABELS = {
    **TIERS,
    "6": "Tier 6 · Medical benefit",
    "NC": "Not covered",
    "EXC": "Not covered",
}
NOTES = {
    "LD": "Limited distribution",
    "MSP": "Mandatory specialty pharmacy",
    "LMSP": "Lumicera specialty pharmacy required",
    "SF": "Two 15-day fills per month for the first three months",
    "RS": "Specialist required",
    "RDX": "Diagnosis restriction",
    "SP": "Specialty pharmacy available",
    "VAC": "Vaccine program",
    "INF": "Infertility",
    "TS": "Tablet splitting",
    "SMKG": "Smoking cessation",
    "OTC": "Over the counter",
    "ACA": "Check preventive eligibility",
    "M": "Medical benefit",
}


def entries(path):
    pages = subprocess.check_output(
        ["pdftotext", "-layout", path, "-"], text=True
    ).split("\f")
    for page, body in enumerate(pages[7:134], 8):
        header, table = body.split("Category\n", 1)
        if (
            "Alphabetical Index" not in header
            or header.index("Tier", header.index("Special Code"))
            - header.index("Special Code")
            != 22
        ):
            raise ValueError(page)
        rows = []
        for line in table.split("NC = Not Covered")[0].splitlines():
            tier = line[126:136].strip()
            if tier:
                # The code column shifts on some pages and touches the
                # quantity on three Tyvaso rows. The tier stays aligned.
                m = re.fullmatch(
                    r"(.+?)(?: +|(?<=cartridges/28))([A-Z-]+)", line[:126].rstrip()
                )
                if not m or tier not in LABELS:
                    raise ValueError(line)
                rows.append([m[1].strip(), tier, m[2]])
            elif text := line[:126].strip():
                rows[-1][0] += " " + text
        for name, tier, codes in rows:
            yield page, name, tier, codes


def build(path, source, counts, products):
    rules = {}
    rows = []
    tiers = Counter()
    for page, name, tier, codes in entries(path):
        tiers[tier] += 1
        parts = [c for c in codes.split("-") if c]
        flags = ("PA", "ST", "QL")
        details = [NOTES[c] for c in parts if c not in flags]
        if tier == "EXC":
            details.append("Plan exclusion")
        # Separate directions from the drug label, keeping brand aliases.
        match = re.search(
            r" \((?:QL\s*=|Only available|Prior Authorization|Step Therapy|Restricted to)",
            name,
            re.IGNORECASE,
        )
        limits = ""
        if match:
            limits = name[match.start() + 2 :]
            name = name[: match.start()]
        if not re.search(r"\d\s*(mg|mcg|ml|gm|%|unit)", name, re.IGNORECASE):
            details.insert(0, "Strength unspecified")
        if limits:
            details.append(limits.removesuffix(")"))
        details.append(f"PDF page {page}")
        bits = "".join("1" if k in parts else "0" for k in flags)
        if "PA" in parts and "members age" in limits.lower():
            bits = "?" + bits[1:]
            details.insert(0, "Age-based preapproval")
        rule = (LABELS[tier], bits, " · ".join(details))
        rows.append([name, rules.setdefault(rule, len(rules)), ""])
    if tuple(tiers[k] for k in LABELS) != counts:
        raise ValueError((path, tiers))
    rows.sort()
    # Match only plain oral tablets/capsules, with explicit doses and
    # no additional restrictions. Leave broad entries searchable.
    rules = list(rules)
    canonical = []
    for name, r, _ in rows:
        match = re.fullmatch(
            r"([a-z]+) (tab|cap) (\d+(?:\.\d+)?mc?g(?:, \d+(?:\.\d+)?mc?g)*)(?: \([A-Z0-9 -]+ equiv\))?",
            name,
        )
        label = ""
        if match and rules[r][1] == "000" and rules[r][2].startswith("PDF page"):
            form = "tablet" if match[2] == "tab" else "capsule"
            doses = re.sub(r"(?<=\d)m", " m", match[3])
            label = f"{match[1]} oral {form} {doses}"
        canonical.append([label, r, ""])
    strengths = matched_strengths(canonical, rules, products, {TIERS[k] for k in "234"})
    return {
        "sources": [source],
        "year": 2027,
        "rows": rows,
        "rules": rules,
        "strengths": strengths,
    }


def add(cache, out, root, mapping):
    files = set()
    products = json.loads((root / "rx/products.json").read_bytes())["products"]
    roster = {k: set() for k in LISTS}
    for path in (root / "data/WI").glob("*.json"):
        data = json.loads(path.read_bytes())
        for plan in data["plans"]:
            pid = plan["id"]
            if not pid.startswith("38345WI"):
                continue
            (brand,) = [k for k, v in LISTS.items() if pid.startswith(v[0])]
            if (
                data["year"] != 2027
                or plan["issuer"] != "Dean Health Plan"
                or plan["links"]["Drug list"]
                != f"https://www.{brand}.com/WIDrugList-2027"
            ):
                raise ValueError(pid)
            roster[brand].add(pid)
    for brand, ids in roster.items():
        _, count, url, digest, counts = LISTS[brand]
        path = fetch(cache / (brand + ".pdf"), url)
        if (
            len(ids) != count
            or ids.intersection(mapping)
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError("Review Wisconsin Prime list for " + brand)
        data = build(path, url, counts, products)
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        mapping.update(dict.fromkeys(sorted(ids), key))
        files.add(key)
    return files

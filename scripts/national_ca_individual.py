"""2027 individual California lists with state-specific requirements."""

import hashlib
import json
import re
from collections import Counter
from itertools import pairwise

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch

LISTS = {
    "27603CA": (
        "https://fm.formularynavigator.com/FBO/143/2027_Select_4_Tier_CA_IND.pdf",
        "bd419508cd68fe444bcac0ea24c88a4533288ea0b3f19ce14a1f61fc9217af2b",
        {"Anthem HMO", "Anthem EPO"},
        11,
        15,
        104,
        2202,
    ),
    "92499CA": (
        "https://www.sharphealthplan.com/docs/default-source/formulary/2027/offexchange_onexchange_formulary.pdf",
        "93b199f4c4a9f29b4ccd4879012405bd19f4d40da2a36d04f5fe46c80613a7de",
        {"Sharp"},
        9,
        26,
        118,
        1942,
    ),
}


def sharp_rows(page):
    # Horizontal rules span three cells. The first column moves between
    # pages but all tier labels share a fixed central band.
    words = page.extract_words()
    borders = sorted(
        {r["top"] for r in page.rects if r["width"] > 130 and r["x0"] < 150}
    )
    for a, b in pairwise(borders):
        line = [w for w in words if a <= w["top"] < b]
        name, tier, notes = [
            " ".join(w["text"] for w in line if lo <= w["x0"] < hi)
            for lo, hi in [(0, 350), (350, 407), (407, 615)]
        ]
        if re.fullmatch("Tier [1-4]|MB|PV", tier):
            yield name, tier, notes
        elif tier and not name.isupper():
            raise ValueError(line)


def anthem_rows(page):
    for row in page.extract_table():
        name, tier, notes = [" ".join((v or "").split()) for v in row]
        if not tier or tier == "Drug Tier":
            continue
        if not re.fullmatch(r"Tier [1-4](?:; OC)?(?:; \$0)?", tier):
            raise ValueError(row)
        yield name, tier, notes


def rule(page, name, tier, notes, sharp):
    flags = "".join(
        "1" if re.search(r"\b" + key + r"\b", notes) else "0"
        for key in ("PA", "ST", "QL")
    )
    parts = []
    if "PA**" in notes:
        flags = "?" + flags[1:]
        parts.append("Preapproval if step not met")
    if sharp:
        parts.append("Draft formulary")
    if not re.search(r"\d", name):
        parts.append("Strength unspecified")
    if tier == "MB":
        tier = "Medical benefit"
    elif tier == "PV":
        tier = "Preventive benefit"
    elif re.search(r"\b(BE|OAC)\b", notes):
        tier += " · Check benefit"
    if notes:
        parts.append(notes)
    parts.append(f"PDF page {page}")
    return tier, flags, " · ".join(parts)


def add(cache, out, plans, products, mapping):
    for prefix, (url, digest, issuers, n, start, end, count) in LISTS.items():
        ids = {
            pid
            for pid, p in plans.items()
            if pid.startswith(prefix) and p["issuer"] in issuers
        }
        if len(ids) != n or ids.intersection(mapping):
            raise ValueError(prefix)
        path = fetch(cache / "ca" / (prefix + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated California formulary " + url)
        sharp = prefix == "92499CA"
        reader = sharp_rows if sharp else anthem_rows
        rules = {}
        rows = []
        pages = Counter()
        with pdfplumber.open(path, pages=range(start, end + 1)) as doc:
            for page in doc.pages:
                for name, tier, notes in reader(page):
                    if not name:
                        raise ValueError(page.page_number)
                    pages[page.page_number] += 1
                    info = rule(page.page_number, name, tier, notes, sharp)
                    rows.append([name, rules.setdefault(info, len(rules)), ""])
                page.close()
        if len(rows) != count or len(pages) != end - start + 1:
            raise ValueError((prefix, len(rows), len(pages)))
        rows.sort()
        data = {"year": 2027, "sources": [url], "rules": list(rules), "rows": rows}
        if sharp:
            data["partial"] = "Sharp 2027 draft"
        else:
            data["strengths"] = matched_strengths(
                rows, list(rules), products, {"Tier 1", "Tier 2", "Tier 3", "Tier 4"}
            )
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        mapping.update(dict.fromkeys(sorted(ids), key))

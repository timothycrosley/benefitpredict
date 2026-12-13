"""Read the 2027 WellSense Clarity New Hampshire retail formulary."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_nh_rx import document
else:
    from national_kaiser_rx import matched_strengths
    from national_nh_rx import document

GUIDE = "https://www.wellsense.org/members/nh/clarity-plans/prescriptions"
URL = "https://www.wellsense.org/hubfs/Pharmacy/NH_Clarity_Plans_Formulary_Guidebook_2027.pdf?hsLang=en"
DIGEST = "1f673f2e9c64500bb88e3ccb59323e7b662a6b5641d52cec1bee9cf1e94b195c"
NOTES = {
    "SP": "Check Accredo specialty pharmacy requirement",
    "OTC": "Over the counter",
    "DS": "30-day supply limit",
    "HCV": "Check hepatitis C tier exception",
    "ACA": "Check preventive pricing",
}
# The first line after a category heading sometimes contains the tier.
MERGED = {
    21: ("VANCOMYCIN IN", "MB"),
    90: ("LEVOTHYROXINE", "2"),
    118: ("brompheniramine-", "1"),
}


def margin(page, side, row):
    # Narrow merged rows print status and limits vertically beyond the
    # normal cell borders. Read the two columns separately, including
    # glyphs beyond the right edge of the table.
    x, y, _, bottom = row.bbox

    def column(left):
        return "".join(
            c["text"].strip()
            for c in page.chars
            if abs(c["x0"] - left - side * 262.2) < 0.6 and y <= c["top"] < bottom
        )

    tier = column(277.7)
    if not tier:
        return None
    name = pdfplumber.utils.extract_text(
        [
            c
            for c in page.chars
            if x <= c["x0"] < 276 + side * 262.2 and y <= c["top"] < bottom
        ]
    )
    note = re.sub(r"QL\(([\d.]+)per(\d+)(days?)\)", r"QL (\1 per \2 \3)", column(284.5))
    return name, tier, note


def entries(page):
    n = page.page_number
    left, right = page.find_tables()
    for side, table in enumerate((left, right)):
        rows = table.extract()
        if rows[0][:3] != ["Drug Name", "Tier", "Requirements\n/ Limits"]:
            raise ValueError(n)
        for i, row in enumerate(rows[1:], 1):
            name, tier, limits = row[:3]
            if tier and not name:
                name, _, limits = rows[i - 1][:3]
                if n == 71 and side == 0 and not name:
                    name, limits = "ERTACZO TOPICAL CREAM 2%", "ST; QL (2 per 1 day)"
            if tier is None and name:
                if n in MERGED and name.startswith(
                    MERGED[n][0] + " " + MERGED[n][1] + "\n"
                ):
                    prefix, tier = MERGED[n]
                    name = name.replace(prefix + " " + tier, prefix, 1)
                    limits = ""
                elif n >= 83 and (entry := margin(page, side, table.rows[i])):
                    name, tier, limits = entry
            if tier:
                yield (
                    " ".join(name.replace("-\n", "-").split()),
                    tier,
                    " ".join(limits.split()),
                )


def rule(tier, limits, n):
    tokens = [s.strip() for s in limits.split(";") if s.strip()]
    label = "Medical benefit" if tier == "MB" else "Tier " + tier
    flags = ["1" if c in tokens else "0" for c in ("PA", "ST", "QL")]
    notes = []
    if tier == "MB" and flags[0] == "0":
        flags[0] = "?"
        notes.append("Medical preapproval may apply")
    for t in tokens:
        if t in ("PA", "ST"):
            continue
        if t.startswith("QL (") and t.endswith(")"):
            flags[2] = "1"
            notes.append(t[4:-1])
        else:
            notes.append(NOTES[t])
    if set(tokens) & {"ACA", "HCV"}:
        label += " · Check special pricing"
    notes.append(f"PDF page {n}")
    return label, "".join(flags), " · ".join(notes)


def build(path, products):
    rows = []
    rules = {}
    counts = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[10:126]:
            for name, tier, limits in entries(page):
                counts[tier] += 1
                ref = rule(tier, limits, page.page_number)
                rows.append([name, rules.setdefault(ref, len(rules)), ""])
            page.close()
    if counts != {"1": 1011, "MB": 602, "2": 461, "4": 235, "3": 124}:
        raise ValueError(counts)
    rows.sort()
    rules = list(rules)
    return {
        "year": 2027,
        "sources": [URL],
        "rows": rows,
        "rules": rules,
        "strengths": matched_strengths(rows, rules, products, {"Tier 1", "Tier 2"}),
    }


def add(cache, out, us, mapping):
    ids = set()
    for file in (us / "data/NH").glob("*.json"):
        county = json.loads(file.read_bytes())
        for plan in county["plans"]:
            pid = plan["id"]
            if not pid.startswith("13219NH"):
                continue
            if county["year"] != 2027 or plan["links"]["Drug list"] != GUIDE:
                raise ValueError(pid)
            for suffix, target in {"01": plan, **plan.get("variants", {})}.items():
                url = (
                    plan["links"]["Summary of benefits"]
                    if suffix == "01"
                    else target["summary"]
                )
                if (
                    not url.startswith(
                        "https://www.wellsense.org/hubfs/Plans/NH_Clarity/2027/2027_SBC_Clarity_NH_"
                    )
                    or not url.endswith(
                        "_"
                        + {"01": "01", "04": "Core3", "05": "Core2", "06": "Core1"}[
                            suffix
                        ]
                        + ".pdf"
                    )
                    or not all(
                        k + " drugs" in target["benefits"]
                        for k in (
                            "Generic",
                            "Preferred brand",
                            "Non-preferred brand",
                            "Specialty",
                        )
                    )
                ):
                    raise ValueError((pid, url))
            ids.add(pid)
    if len(ids) != 7 or ids.intersection(mapping):
        raise ValueError(ids)
    path = document(cache / "nhcore/wellsense.pdf", URL, DIGEST)
    data = build(path, json.loads((us / "rx/products.json").read_bytes())["products"])
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(ids), key))
    return {key}

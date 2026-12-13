"""Medical Mutual Ohio 2027 ACA formulary and 30-day retail SBC terms."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch

URL = "https://www.medmutual.com/2027Drugs"
DIGEST = "f36969afaf8cc607cfcf6cfb2315211d98cccababd76193681af1b2efa7c349d"
SUMMARIES = json.loads(Path(__file__).with_suffix(".json").read_bytes())
TIERS = {
    "1A": "Standard Plus preventive generic",
    "1B": "Generic",
    "2": "Preferred brand",
    "3": "Non-preferred brand",
    "4": "Specialty",
    "5": "ACA preventive",
}
NOTES = {
    "LA": "Limited pharmacy availability",
    "OTC": "Over the counter",
    "ACA": "May cost $0 for qualifying preventive use",
}
# Column boundaries disappear at these page breaks in the pinned PDF.
BOTTOM = {
    22: (
        "amoxicillin-pot clavulanate oral tablet 250-125 mg, 500-125 mg, 875-125 mg",
        "",
    ),
    99: ("tolvaptan (polycys kidney dis) oral tablet 15 mg, 30 mg", "PA; LA; QL"),
    102: (
        "evexithroid oral tablet 120 mg, 15 mg, 180 mg, 30 mg, 45 mg, 60 mg, 75 mg, 90 mg",
        "",
    ),
}


def document(path, url, digest):
    path = fetch(path, url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review updated Medical Mutual document " + url)
    return path


def build(path, products):
    rules = {}
    rows = []
    counts = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[12:159]:
            n = page.page_number
            left, right = page.extract_tables()
            for table in (left, right):
                for name, tier, limits in table[2:]:
                    if not name and tier:
                        name, limits = BOTTOM[n]
                    # Two merged cells immediately following section headings.
                    if n == 23 and (name or "").startswith("BAXDELA 2\n"):
                        name, tier, limits = (
                            name.replace("BAXDELA 2", "BAXDELA"),
                            "2",
                            "",
                        )
                    if n == 39 and (name or "").startswith("AIMOVIG 2 PA; QL\n"):
                        name, tier, limits = (
                            name.replace("AIMOVIG 2 PA; QL", "AIMOVIG"),
                            "2",
                            "PA; QL",
                        )
                    if not tier:
                        continue
                    counts[tier] += 1
                    name = " ".join(name.replace("-\n", "-").split())
                    name = re.sub(
                        r"(tablet|capsule|\(dr/ec\)|solution|soluble)(?=\d)",
                        r"\1 ",
                        name,
                        flags=re.IGNORECASE,
                    )
                    codes = " ".join(limits.split()).split("; ")
                    flags = "".join(
                        "1" if c in codes else "0" for c in ("PA", "ST", "QL")
                    )
                    notes = [
                        NOTES[c] for c in codes if c and c not in ("PA", "ST", "QL")
                    ]
                    if tier == "1A":
                        notes.append(
                            "Check whether your plan includes Standard Plus preventive drugs at $0"
                        )
                    if tier == "5" and "ACA" not in codes:
                        notes.append(NOTES["ACA"])
                    if not re.search(
                        r"\d\s*(?:mg|mcg|ml|gm|%|unit|meq|gram)", name, re.IGNORECASE
                    ):
                        notes.append("Strength unspecified")
                    notes.append(f"PDF page {n}")
                    rule = (f"Tier {tier} · {TIERS[tier]}", flags, " · ".join(notes))
                    rows.append([name, rules.setdefault(rule, len(rules)), ""])
            page.close()
    if counts != {"1A": 246, "1B": 1310, "2": 251, "3": 441, "4": 438, "5": 366}:
        raise ValueError(counts)
    rows.sort()
    rules = list(rules)
    return {
        "year": 2027,
        "sources": [URL],
        "rows": rows,
        "rules": rules,
        "strengths": matched_strengths(
            rows, rules, products, {r[0] for r in rules if r[0].startswith("Tier 1")}
        ),
    }


def add(cache, out, us, mapping):
    cache = cache / "medmutual"
    schedules = {}
    filings = json.loads((us / "filings/OH2027.json").read_bytes())
    for file in (us / "data/OH").glob("*.json"):
        county = json.loads(file.read_bytes())
        for plan in county["plans"]:
            pid = plan["id"]
            if not pid.startswith("80627OH"):
                continue
            for suffix, target in {"01": plan, **plan.get("variants", {})}.items():
                key = pid + "-" + suffix
                url, digest, costs = SUMMARIES[key]
                summary = (
                    plan["links"]["Summary of benefits"]
                    if suffix == "01"
                    else target["summary"]
                )
                if (
                    county["year"] != 2027
                    or plan["links"]["Drug list"] != URL
                    or summary != url
                    or len(costs) not in (1, 4)
                ):
                    raise ValueError(key)
                # Formulary p.12 makes tier 1A conditional on plan participation.
                # Confirm both the federal filing note and the filed charge.
                (note,) = [
                    filings["notes"][i][3]
                    for i in filings["plans"][key]
                    if filings["notes"][i][0] == "Generic drugs"
                ]
                plus = (
                    "Tier 1A Generic Standard Plus Preventive" in note
                    and "Tier 1B" in note
                )
                if plus and target["benefits"]["Generic drugs"] not in (
                    "No Charge",
                    "$0.00",
                ):
                    raise ValueError(key)
                if key not in schedules:
                    document(cache / (key + ".pdf"), url, digest)
                    schedules[key] = {
                        "url": url,
                        "medmutual": True,
                        "suffix": suffix,
                        "charges": (costs * 4 if len(costs) == 1 else costs)
                        + ["No Charge" if plus else None],
                    }
    ids = {k[:-3] for k in schedules}
    if schedules.keys() != SUMMARIES.keys() or ids.intersection(mapping):
        raise ValueError("Review Medical Mutual plans")
    data = build(
        document(cache / "formulary.pdf", URL, DIGEST),
        json.loads((us / "rx/products.json").read_bytes())["products"],
    )
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(ids), key))
    (out / "retail").mkdir(exist_ok=True)
    (out / "retail/OH2027.json").write_text(
        json.dumps(schedules, sort_keys=True, separators=(",", ":")) + "\n"
    )
    return {key}

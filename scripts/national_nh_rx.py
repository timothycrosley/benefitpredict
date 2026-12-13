"""Harvard Pilgrim Core NH 2027 retail tiers, including reduced Silver designs."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_maine_rx import entries
    from .national_sbc import fetch
else:
    from national_kaiser_rx import matched_strengths
    from national_maine_rx import entries
    from national_sbc import fetch

SUMMARIES = json.loads(Path(__file__).with_suffix(".json").read_bytes())
GUIDE = "https://www.harvardpilgrim.org/2027CoreNH"
BASE = "https://contenthub-aem.optumrx.com/content/dam/contenthub/rx-assets/en/documents/clients/harvard-pilgrim/hphc-formulary-documents/2027-oe/"
DIGESTS = {
    4: "af60ab4e209db105a89a9bb755e1571dd5f054c040e28a12a38ccc2c71d877fd",
    5: "bfe00e0f92b73872ca497f21ff637d76be61ac9524e307d1ce591ad73d92a722",
}
COUNTS = {4: [1073, 414, 383, 159], 5: [97, 986, 410, 381, 160]}


def document(path, url, digest):
    path = fetch(path, url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review updated Core NH document " + url)
    return path


def rule(tier, notes, page):
    if "NTM" in notes:
        raise ValueError("Review new-to-market exclusion")
    age = "PA:" in notes
    flags = "".join(
        "1" if re.search(r"\b" + code + r"\b", notes) else "0"
        for code in ("PA", "ST", "QL")
    )
    if age:
        flags = "?" + flags[1:]
    label = {"MD": "Medical benefit", "$0": "Check $0 eligibility"}.get(
        tier, "Tier " + tier
    )
    if re.search(r"\b(WH|ACA|DIAB)\b|cancer mandate|infertility", notes, re.IGNORECASE):
        label += " · Check special pricing"
    details = ["Age-based preapproval"] if age else []
    for part in notes.split(";"):
        part = part.strip()
        if part in ("", "PA", "ST", "QL"):
            continue
        details.append(
            {
                "HSA": "Check preventive deductible waiver",
                "WH": "Check women’s preventive eligibility",
                "ACA": "Check $0 preventive eligibility",
                "DIAB": "Check diabetes cost limits",
            }.get(part, part.replace("AL (", "Age limit ("))
        )
    details.append(f"PDF page {page}")
    return label, flags, " · ".join(details)


def formulary(cache, n, products):
    name = f"HPHC-NH-{n}T-Comprehensive.pdf"
    path = document(cache / name, BASE + name, DIGESTS[n])
    rows = []
    rules = {}
    counts = Counter()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[3:113]:
            for drug, tier, notes, number in entries(page):
                counts[tier] += 1
                ref = rule(tier, notes, number)
                rows.append([drug, rules.setdefault(ref, len(rules)), ""])
            page.close()
    expected = {"MD": 77, "$0": 264, **{str(i): v for i, v in enumerate(COUNTS[n], 1)}}
    if counts != expected:
        raise ValueError(counts)
    rows.sort()
    rules = list(rules)
    generic = {
        r[0]
        for r in rules
        if r[0].startswith("Tier 1") or (n == 5 and r[0].startswith("Tier 2"))
    }
    strengths = matched_strengths(rows, rules, products, generic)
    return {
        "year": 2027,
        "sources": [BASE + name],
        "rows": rows,
        "rules": rules,
        "strengths": strengths,
    }


def add(cache, out, us, mapping):
    cache = cache / "nhcore"
    schedules = {}
    plans = {}
    for file in (us / "data/NH").glob("*.json"):
        county = json.loads(file.read_bytes())
        for p in county["plans"]:
            pid = p["id"]
            if not pid.startswith("59025NH"):
                continue
            for suffix, target in {"01": p, **p.get("variants", {})}.items():
                key = pid + "-" + suffix
                url, digest, costs = SUMMARIES[key]
                summary = (
                    p["links"]["Summary of benefits"]
                    if suffix == "01"
                    else target["summary"]
                )
                n = len(costs)
                if (
                    county["year"] != 2027
                    or summary.replace("http:", "https:") != url
                    or p["links"]["Drug list"] != GUIDE + str(n) + "T"
                    or plans.setdefault(pid, n) != n
                ):
                    raise ValueError(key)
                if key not in schedules:
                    document(cache / (key + ".pdf"), url, digest)
                    schedules[key] = {
                        "url": summary,
                        "coreNH": n,
                        "suffix": suffix,
                        "charges": costs,
                    }
    if schedules.keys() != SUMMARIES.keys() or plans.keys() & mapping.keys():
        raise ValueError("Review Core NH plan roster")
    products = json.loads((us / "rx/products.json").read_bytes())["products"]
    files = {}
    for n in DIGESTS:
        data = formulary(cache, n, products)
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        files[n] = key
    mapping.update({pid: files[n] for pid, n in sorted(plans.items())})
    (out / "retail").mkdir(exist_ok=True)
    (out / "retail/NH2027.json").write_text(
        json.dumps(schedules, sort_keys=True, separators=(",", ":")) + "\n"
    )
    return set(files.values())

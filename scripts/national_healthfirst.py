"""2027 Healthfirst Leaf, Leaf Premier and Leaf Premier Plus in New York."""

import hashlib
import io
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import pdfplumber

if __package__:
    from .national_ca_rx import product_name
    from .national_sbc import examples, fetch
    from .national_uhc_rx import oral_prices
else:
    from national_ca_rx import product_name
    from national_sbc import examples, fetch
    from national_uhc_rx import oral_prices

PLANS = json.loads(Path(__file__).with_suffix(".json").read_bytes())
LIST = "https://assets.healthfirst.org/pdf_n2AvlC3MqWw5/2027-leaf-leaf-premier-ep-hmo-nysoh-formulary-english"
DIGEST = "0bd82f04a69189347070970341f4b7cdda6490a5e9b66178ef38ee1c43e5af32"
# Member summaries, pages 1–5. Outpatient facility for diagnostics. A
# trailing d means the amount applies after the deductible.
SERVICES = (
    "Primary care",
    "Specialist",
    "Urgent care",
    "Emergency room",
    "Lab tests",
    "Imaging",
    "X-rays",
    "Tier 1 drugs",
    "Tier 2 drugs",
    "Tier 3 drugs",
)
PREMIER = {
    "bronze-leaf-premier": (4500, 12000, "35 75d 75d 750d 35d 175d 75d 10d 35d 50%d"),
    "silver-leaf-premier": (3750, 10100, "35 55d 70d 500d 55 175 55 10 55 45%d"),
    "gold-leaf-premier": (1175, 7800, "25 45d 60d 175d 45 60 45 7 50 100"),
    "platinum-leaf-premier": (0, 5000, "10 35 55 100 35 35 35 5 50 85"),
    "silver-leaf-premier-plus": (
        2450,
        10000,
        "30d 60d 70d 500d 60d 175d 60d 15 55 45%d",
    ),
    "gold-leaf-premier-plus": (950, 6800, "30d 45d 60d 250d 45d 60d 45d 10 50 100"),
}


def summaries(cache):
    result = {}
    for name, doc in PLANS.items():
        url = doc["url"]
        path = fetch(cache / url.split("/")[-1], url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != doc["sha256"]:
            raise ValueError("Review Healthfirst summary " + url)
        text = " ".join(
            subprocess.check_output(
                ["pdftotext", "-layout", path, "-"], text=True
            ).split()
        )
        if "without a referral" not in text or "2027" not in text:
            raise ValueError(url)
        for pid in doc["plans"]:
            result[pid] = (name, url, examples(text))
    return result


def attach(plan, docs):
    name, url, totals = docs[plan["id"]]
    if plan["nyStandard"] != (name not in PREMIER):
        raise ValueError(name)
    plan.update(examples=totals, referral="No")
    plan["links"].update({"Summary of benefits": url, "Drug list": LIST})
    plan["links"].pop("Benefit details", None)
    plan["benefits"]["Preventive drugs"] = "No Charge"
    if name not in PREMIER:
        return
    ded, limit, rules = PREMIER[name]
    plan.update(
        ded=[ded],
        max=[limit],
        family={"ded": [[ded, 2 * ded]], "max": [[limit, 2 * limit]]},
    )
    b = plan["benefits"]
    b["Eligible preventive care"] = "No Charge"
    for service, fee in zip(SERVICES, rules.split(), strict=True):
        b[service] = (
            ("" if "%" in fee else "$")
            + fee.removesuffix("d")
            + (" after deductible" if fee.endswith("d") else "")
        )
    b["Outpatient mental health"] = b["Primary care"]
    if name.endswith("-plus"):
        plan["initialCopays"] = {
            s: [1, int(b[s].split()[0][1:])]
            for s in ["Primary care", "Specialist", "Outpatient mental health"]
        }


def extract(path):
    # The published file has whitespace before its PDF header. Offsets
    # within the cross-reference table are relative to that header.
    with pdfplumber.open(io.BytesIO(path.read_bytes().lstrip())) as pdf:
        for page in pdf.pages[6:115]:
            words = page.extract_words(x_tolerance=1.5)
            ends = sorted(
                {
                    r["top"]
                    for r in page.rects
                    if 340 < r["x0"] < 345 and r["width"] > 60 and r["height"] < 1
                }
            )
            count = 0
            for top, bottom in zip(ends, ends[1:], strict=False):
                row = [w for w in words if top < (w["top"] + w["bottom"]) / 2 < bottom]
                name, tier, note = (
                    " ".join(w["text"] for w in row if lo <= w["x0"] < hi)
                    for lo, hi in [(0, 340), (340, 409), (409, 600)]
                )
                if not tier.isdigit():
                    continue
                if not name or tier not in {"0", "1", "2", "3"}:
                    raise ValueError((page.page_number, name, tier))
                count += 1
                yield page.page_number, name, tier, note
            if count != sum(
                365 < w["x0"] < 385 and w["text"][0].isdigit() and w["bottom"] < 716
                for w in words
            ):
                raise ValueError(page.page_number)
            page.close()


def rule(tier, note, page):
    # PA** applies only if the step is not met. Some products also
    # carry an independent PA requirement.
    pa = "1" if re.search(r"\bPA\b(?!\*)", note) else "?" if "PA**" in note else "0"
    flags = (
        pa
        + ("1" if re.search(r"\bST\b", note) else "0")
        + ("1" if re.search(r"\bQL\b", note) else "0")
    )
    label = "Tier " + tier
    if "^" in note:
        label += " · Medical benefit"
        note = note.replace("^", "Check medical benefit and primary care copay")
    elif "$0" in note:
        label += " · Check waiver"
    detail = note.replace("PA**", "Preapproval if step not met")
    return label, flags, (detail + " · " if detail else "") + f"PDF page {page}"


def add(cache, out, us, mapping):
    roster = {pid for doc in PLANS.values() for pid in doc["plans"]}
    current = {
        p["id"]
        for path in (us / "data/NY27").glob("*.json")
        for p in json.loads(path.read_bytes())["plans"]
        if p["links"].get("Drug list") == LIST
    }
    if current != roster or roster.intersection(mapping):
        raise ValueError("Review Healthfirst plan matches")
    path = fetch(cache / "healthfirst-2027", LIST)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review revised Healthfirst list")
    prices = oral_prices(us)
    rows = []
    tiers = Counter()
    rules = {}
    for page, name, tier, note in extract(path):
        tiers[tier] += 1
        key = (product_name(name) or "").lower()
        rows.append(
            [
                name,
                rules.setdefault(rule(tier, note, page), len(rules)),
                prices.get(key, ""),
            ]
        )
    if tiers != {"0": 183, "1": 2357, "2": 341, "3": 695}:
        raise ValueError(tiers)
    data = {"year": 2027, "sources": [LIST], "rows": sorted(rows), "rules": list(rules)}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    mapping.update(dict.fromkeys(sorted(roster), key))
    return {key}

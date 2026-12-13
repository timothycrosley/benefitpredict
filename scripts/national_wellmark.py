"""Wellmark Blue Rx Essentials, 2027 Iowa and South Dakota marketplace plans."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

SEARCH = "https://wellmark.adaptiverx.com/webSearch/index?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B686523E15BA50A3675"
PDF = "https://wellmark.adaptiverx.com/web/pdf?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B689ECC150E9A02E874"
SHA = "d7912dd6da1bd6acc41607c70650f5be34d773c601182d49ccd82bda5af7f7fa"
MARKETS = {"IA": ("25896IA", 10), "SD": ("50305SD", 14)}
TIERS = {
    "TIER 1": "Tier 1",
    "TIER 2": "Tier 2",
    "TIER 3": "Tier 3",
    "SP-M": "Specialty · Medical benefit",
    "SP-P": "Preferred specialty",
    "SP-NP": "Non-preferred specialty",
    "SBG": "Specialty biosimilar or generic",
    "P&T": "Not covered",
    "RX-DME": "Pharmacy equipment",
}
SERVICES = ["Generic drugs", "Preferred brand drugs", "Non-preferred brand drugs"]


def entries(path):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[4:321]:
            # One tall row spans the whole page without table borders.
            if page.page_number == 256:
                if "HEMGENIX" not in page.extract_text():
                    raise ValueError(page.page_number)
                yield (
                    256,
                    "HEMGENIX",
                    "HEMGENIX · etranacogene dezaparvovec-drlb",
                    "SP-M",
                    "PA, S",
                )
                page.close()
                continue
            (table,) = page.extract_tables(
                {
                    "vertical_strategy": "explicit",
                    "explicit_vertical_lines": [50, 172.88, 321.36, 423.76, 562],
                }
            )
            if table[0] != [
                "BRAND NAME",
                "DRUG DESCRIPTION (RX)",
                "TIER",
                "LIMITS & RESTRICTIONS",
            ]:
                raise ValueError(page.page_number)
            count = Counter()
            for row in table[1:]:
                brand, name, tier, note = [" ".join(cell.split()) for cell in row]
                if tier not in TIERS:
                    continue  # Full-width category title.
                count[tier] += 1
                yield (
                    page.page_number,
                    brand,
                    name,
                    tier,
                    note.replace("MN- PA", "MN-PA"),
                )
            printed = Counter(re.findall("|".join(TIERS), page.extract_text()))
            if count != printed:
                raise ValueError((page.page_number, count, printed))
            page.close()


def rule(page, tier, note):
    # PA-QL is needed only to exceed a limit, independent of ordinary PA.
    tokens = {part.split()[0] for part in note.split(", ") if part}
    pa = "1" if tokens & {"PA", "MN-PA"} else "?" if "PAV" in tokens else "0"
    flags = pa + "0" + ("1" if tokens & {"QL", "QLV", "PA-QL"} else "0")
    label = TIERS[tier]
    details = []
    if tier == "P&T":
        details.append("Awaiting formulary review")
    if tokens & {"GA", "AL", "CV", "S"} and tier.startswith("TIER"):
        label += " · Check eligibility"
    for key, text in [
        ("PA-QL", "Preapproval for extra quantity"),
        ("PAV", "Preapproval varies"),
        ("GA", "Brand may cost extra when a generic is available"),
        ("CV", "Coverage varies by diagnosis"),
        ("AL", "Age limit"),
        ("QLV", "Quantity limit varies"),
        ("MN-PA", "Medical necessity preapproval"),
        ("S", "Specialty drug"),
    ]:
        note = re.sub(rf"(^|, ){key}(?= |,|$)", rf"\g<1>{text}", note)
    if note:
        details.append(note)
    details.append(f"PDF page {page}")
    return label, flags, " · ".join(details)


def doses(brand, name, codes):
    # Keep every form in a multi-form entry searchable, even when only
    # some of its tablets and capsules have an exact survey price.
    if not re.fullmatch("[a-z]+(?: [a-z]+)*", brand) or not name.startswith(
        brand + " "
    ):
        return []
    prefix = "pantoprazole" if brand == "pantoprazole sodium" else brand
    text = name[len(brand) + 1 :]
    options = []
    for part in text.removeprefix("(").removesuffix(")").split(", "):
        raw = f"{brand} {part}"
        match = re.fullmatch(r"(\d+(?:\.\d+)?) (mg|mcg) (tab|cap)( dr)?", part)
        code = ""
        if match and (
            brand != "pantoprazole sodium" or part in {"20 mg tab dr", "40 mg tab dr"}
        ):
            dose, unit, form, dr = match.groups()
            release = "delayed release " if dr else ""
            kind = "tablet" if form == "tab" else "capsule"
            code = codes.get(f"{prefix} {dose} {unit} {release}oral {kind}", "")
        options.append([raw, code])
    return options if any(code for _, code in options) else []


def build(path, products):
    codes = {}
    for code, (name, _, unit) in products.items():
        if unit in {"tablet", "capsule"}:
            codes[name.lower()] = code if name.lower() not in codes else ""
    totals = Counter()
    rules = {}
    items = []
    for page, brand, name, tier, note in entries(path):
        totals[tier] += 1
        info = rule(page, tier, note)
        items.append((name, rules.setdefault(info, len(rules)), brand, info[0]))
    if tuple(totals[k] for k in TIERS) != (1454, 371, 597, 684, 467, 156, 71, 74, 67):
        raise ValueError(totals)
    rows = []
    strengths = {}
    for i, (name, r, brand, label) in enumerate(sorted(items)):
        rows.append([name, r, ""])
        if label in ("Tier 1", "Tier 2", "Tier 3") and (
            opts := doses(brand, name, codes)
        ):
            strengths[i] = opts
    return {
        "year": 2027,
        "sources": [PDF],
        "rows": rows,
        "rules": list(rules),
        "strengths": strengths,
    }


def schedule(root):
    plans = {}
    for state, (prefix, count) in MARKETS.items():
        for file in (root / "data" / state).glob("*.json"):
            data = json.loads(file.read_bytes())
            for p in data["plans"]:
                pid = p["id"]
                if not pid.startswith(prefix):
                    continue
                if data["year"] != 2027 or p["links"]["Drug list"] != SEARCH:
                    raise ValueError(pid)
                for suffix, v in {"01": p, **p.get("variants", {})}.items():
                    url = (
                        v["summary"]
                        if suffix != "01"
                        else p["links"]["Summary of benefits"]
                    )
                    row = [url, *(v["benefits"][s] for s in SERVICES)]
                    key = pid + "-" + suffix
                    if plans.setdefault(key, row) != row:
                        raise ValueError(key)
        if sum(k.startswith(prefix) and k.endswith("-01") for k in plans) != count:
            raise ValueError(state)
    return plans


def add(cache, out, root, mapping):
    plans = schedule(root)
    if (
        hashlib.sha256(json.dumps(plans, sort_keys=True).encode()).hexdigest()
        != "ce9ea29368dd74e7429752632b4d3accdb2bc7e1fff5995d6781dd71cf7d469a"
    ):
        raise ValueError("Review Wellmark plan and variant schedules")
    path = fetch(cache / "well.pdf", PDF)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Review Wellmark formulary")
    data = build(path, json.loads((root / "rx/products.json").read_bytes())["products"])
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    key = hashlib.sha256(raw.encode()).hexdigest()[:16]
    (out / (key + ".json")).write_text(raw)
    for state, (prefix, _) in MARKETS.items():
        ids = sorted(
            k[:-3] for k in plans if k.startswith(prefix) and k.endswith("-01")
        )
        if set(ids).intersection(mapping[state]):
            raise ValueError("Duplicate Wellmark mapping")
        mapping[state].update(dict.fromkeys(ids, key))
    return {key}

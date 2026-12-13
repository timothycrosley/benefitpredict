"""2027 Nevada individual formularies with issuer-specific tier and limit legends."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_sbc import fetch
    from .national_wellpoint_rx import read_rows
else:
    from national_kaiser_rx import matched_strengths
    from national_sbc import fetch
    from national_wellpoint_rx import read_rows

LISTS = {
    "anthem": (
        "https://fm.formularynavigator.com/FBO/143/2027_Select_4_Tier_NV_IND.pdf",
        "https://www.anthem.com/nv/pharmacy-information/drug-list-formulary",
        "48519276a115c4e271072e537fafa1eba58bffd3f2bc91b6aff379b4d82f5f0a",
        {"60156NV": 15, "11765NV": 5},
        {"Tier 1": 1183, "Tier 2": 564, "Tier 3": 328, "Tier 4": 242, "NF": 1},
    ),
    "hpn": (
        "https://healthplanofnevada.com/content/dam/hpnv-public-sites/health-plan-of-nevada/documents/pharmacy/2027/UHC9017_26.1_Individual%20Essential%204%20tier%20PDL_JAN27_FINAL.pdf",
        "https://healthplanofnevada.com/member/individual-plan-pdls",
        "f0f64e297457bfc5f931ae112b23faecafaef473a26de624a9a3a15b6c4a9418",
        {"95865NV": 27},
        {"1": 825, "2": 366, "3": 314, "4": 439, "NF": 35},
    ),
    "imp": (
        "https://www.caremark.com/content/dam/enterprise/headless/caremark/cmk/en/assets/clinical/drug-lists-client/ltr-i/Imperial_Health_Exchange_4T_NV.pdf",
        "https://www.caremarkrxplaninfo.com/imperialhealth.html",
        "5efa0bff632dfca5eada37d802a2c478bb775002fbb657791e08b669f5f1b3b4",
        {"43314NV": 6},
        {"1": 224, "2": 2448, "3": 367, "4": 192, "5": 732},
    ),
}


# Each shaded tier box spans the whole drug entry, including wrapped limits.
def hpn(page):
    words = page.extract_words()
    for r in page.rects:
        if not 30 < r["width"] < 33 or r["top"] < 60:
            continue
        x = r["x0"]
        row = [
            w for w in words if r["top"] < (w["top"] + w["bottom"]) / 2 < r["bottom"]
        ]
        name, tier, note = [
            " ".join(w["text"] for w in row if low <= w["x0"] < high)
            for low, high in [(x - 160, x), (x, x + 32), (x + 32, x + 104)]
        ]
        yield name, tier, note


# Use the horizontal rules below each name to keep quantity limits intact.
def imperial(page):
    words = page.extract_words()
    lines = sorted(
        {
            r["top"]
            for r in page.rects
            if 92 < r["x0"] < 100 and r["width"] > 230 and r["height"] < 2
        }
    )
    for w in words:
        if not (360 < w["x0"] < 394 and 60 < w["top"] < 725 and w["text"].isdigit()):
            continue
        start = max((y for y in lines if y < w["top"]), default=w["top"] - 2)
        end = min((y for y in lines if y > w["top"]), default=724)
        row = [z for z in words if max(start, w["top"] - 3) < z["top"] < end]
        name, tier, note = [
            " ".join(z["text"] for z in row if lo <= z["x0"] < hi)
            for lo, hi in [(90, 342), (342, 405), (405, 560)]
        ]
        yield name, tier, note


def requirements(tier, note, page, carrier):
    codes = set(re.findall(r"\b(?:PA|QL|ST)\b", note))
    # HPN page 7 explicitly requires prior authorization for step therapy.
    if carrier == "hpn" and "ST" in codes:
        codes.add("PA")
    flags = "".join("1" if k in codes else "0" for k in ("PA", "ST", "QL"))
    label = "Non-formulary" if tier == "NF" else "Tier " + tier
    return label, flags, " · ".join(filter(None, [note, f"PDF page {page}"]))


def records(pdf, carrier):
    if carrier == "anthem":
        yield from read_rows(pdf, 70)
        return
    reader, pages = (
        (hpn, pdf.pages[7:41]) if carrier == "hpn" else (imperial, pdf.pages[:133])
    )
    for page in pages:
        for name, tier, note in reader(page):
            if not name:
                raise ValueError((carrier, page.page_number, tier))
            yield name, tier, requirements(tier, note, page.page_number, carrier)
        page.close()


def add(cache, out, root, mapping):
    plans = {}
    for path in (root / "data/NV27").glob("*.json"):
        d = json.loads(path.read_bytes())
        if d["year"] != 2027:
            raise ValueError(path)
        plans.update({p["id"]: p for p in d["plans"]})
    files = set()
    for carrier, (url, source, digest, counts, expected) in LISTS.items():
        ids = {pid for pid in plans if pid[:7] in counts}
        if Counter(pid[:7] for pid in ids) != counts or ids & mapping.keys():
            raise ValueError("Review Nevada roster " + carrier)
        if carrier == "anthem" and any(
            "Anthem" not in plans[pid]["name"] for pid in ids
        ):
            raise ValueError("Review Nevada Anthem products")
        path = fetch(cache / "nevada" / (carrier + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated Nevada list " + url)
        rules, rows, tiers = {}, [], Counter()
        with pdfplumber.open(path) as pdf:
            for name, tier, details in records(pdf, carrier):
                rows.append([name, rules.setdefault(details, len(rules)), ""])
                tiers[tier] += 1
        if tiers != expected:
            raise ValueError((carrier, tiers))
        rows.sort()
        data = {
            "year": 2027,
            "sources": [url, source],
            "rules": list(rules),
            "rows": rows,
        }
        if carrier == "anthem":
            products = json.loads((root / "rx/products.json").read_bytes())["products"]
            data["strengths"] = matched_strengths(
                rows, list(rules), products, set(expected) - {"NF"}
            )
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        mapping.update(dict.fromkeys(sorted(ids), key))
        files.add(key)
    return files

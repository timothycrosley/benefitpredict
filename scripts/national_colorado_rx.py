"""Reviewed 2027 Colorado marketplace formularies, without inferred prices."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

ANTHEM = "https://fm.formularynavigator.com/FBO/143/2027_Select_5_Tier_CO_IND.pdf"
ACCESS = "https://coaccesschoice.com/__l5e/assets-v1/79e46e6a-676c-4f2f-a4c2-4f1f6cad40aa/coa-formulary-2027.pdf"
UHC = "https://www.uhc.com/content/dam/uhcdotcom/en/ifp/pdls/IFP_M58661-CO_UHC_IFP_PY27_CO_PDL_v2.pdf"
DOCUMENTS = {
    "97879CO": (
        38,
        "https://www.uhc.com/xcodruglist2027",
        UHC,
        "7244b7bbc66c2b7753055a99afe75e5d86af5fe7de2172d0c0e0d7614160d4ee",
        3097,
    ),
    "76680CO": (
        44,
        "https://www.anthem.com/COSelectdrugtier4",
        ANTHEM,
        "b22c6801578f981444dfb09c97ab4fa85d268041bfd062e2b1d3feaa65b9f376",
        1980,
    ),
    "11555CO": (
        7,
        ACCESS,
        ACCESS,
        "0bad6b1da0caf429b5ec6f6d2c330dc106486f80ea7cdc286d617f952bb05a10",
        4771,
    ),
}

NOTES = {
    "BE": "Possible benefit exclusion",
    "DO": "Dose optimization",
    "SP": "Specialty pharmacy",
    "LD": "Limited distribution",
    "$0": "Check preventive benefit",
    "$0 ($0 copay for pre-exposure prophylaxis)": "Check preventive benefit for pre-exposure prophylaxis",
    "INF": "Infertility",
    "LMSP": "Lumicera specialty pharmacy required",
    "MSP": "Specialty pharmacy required",
    "M": "Medical benefit",
    "OTC": "Over the counter",
    "RDX": "Diagnosis restriction",
    "RS": "Specialist restriction",
    "SF": "Two 15-day fills per month for the first three months",
    "SMKG": "Smoking cessation",
    "VAC": "Vaccine program",
    "¢": "RxCENTS",
}


def anthem(pdf):
    for page in pdf.pages[7:71]:
        for table in page.extract_tables():
            if table[0] != ["Drug Name", "Tier", "Notes"]:
                raise ValueError("Review Anthem columns")
            for name, tier, note in table[1:]:
                if not tier and name.startswith("*"):
                    continue
                if not re.fullmatch(r"Tier [1-5]|M", tier):
                    raise ValueError(tier)
                name = " ".join(name.replace("-\n", "-").split())
                if tier == "M":
                    tier = "Medical service drug"
                yield name, tier, " ".join(note.split()).split("; ")
        page.close()


def access(pdf):
    # The alphabetical index repeats in the second half, grouped by condition.
    # Anchor each row on its tier column so long instructions stay with the drug.
    for page in pdf.pages[:359]:
        words = [
            (round(w["x0"], 1), w["top"], w["text"])
            for w in page.extract_words(x_tolerance=1)
        ]
        (end,) = [y for x, y, z in words if z == "=Not"]
        lines = [(y, z) for x, y, z in words if x == 420 and z not in ("C", "Tier")]
        for (y, tier), (stop, _) in zip(lines, lines[1:] + [(end, "")], strict=True):
            if tier == "EX":  # EXC has no definition in the printed key.
                continue
            if not re.fullmatch(r"[1-6]|NC", tier):
                raise ValueError(tier)
            name = " ".join(v for x, k, v in words if y - 2 < k < stop - 2 and x < 317)
            codes = " ".join(
                v for x, k, v in words if y - 2 < k < stop - 2 and 317 <= x < 419
            )
            if not name or not codes or name.count("(") != name.count(")"):
                raise ValueError(name)
            yield (
                name,
                "Not covered" if tier == "NC" else "Tier " + tier,
                codes.split("-"),
            )
        page.close()


def united(pdf):
    # Tier shading provides the row boundaries on both halves of each page.
    for page in pdf.pages[8:86]:
        words = page.extract_words(x_tolerance=1.5, y_tolerance=1)
        digits = [
            w["text"]
            for w in words
            if (203 < w["x0"] < 227 or 480 < w["x0"] < 505)
            and re.fullmatch("[1-5]", w["text"])
            and w["top"] < 735
        ]
        rows = 0
        for r in page.rects:
            if abs(r["width"] - 27) >= 0.1:
                continue
            x = r["x0"]
            line = [
                w
                for w in words
                if r["top"] <= (w["top"] + w["bottom"]) / 2 < r["bottom"]
                and x - 158 <= w["x0"] < x + 104
            ]
            name = " ".join(w["text"] for w in line if w["x0"] < x)
            tier = " ".join(w["text"] for w in line if x <= w["x0"] < x + 27)
            note = " ".join(w["text"] for w in line if x + 27 <= w["x0"])
            if (name, tier) in {("Drug name", "Tier"), ("Antivirals", "")}:
                continue
            if not name or not re.fullmatch("[1-5]", tier):
                raise ValueError((page.page_number, name, tier))
            rows += 1
            yield (
                name.replace(" .", "."),
                "Tier " + tier,
                [v.strip() for v in note.replace(" .", ".").split(";")],
            )
        if rows != len(digits) or not rows:
            raise ValueError("Check UHC tier column on page " + str(page.page_number))
        page.close()


def rule(name, tier, codes, united_plan=False):
    flags = "".join("1" if c in codes else "0" for c in ("PA", "ST", "QL"))
    notes = []
    if not re.search(
        r"\d+(?:\.\d+)?\s*(?:mcg|mg|gm|ml|%|units?)",
        name.split("(QL=")[0],
        re.IGNORECASE,
    ):
        notes.append("Strength unspecified")
    if "prior authorization" in name.lower():
        flags = "?" + flags[1:]
        notes.append("Check preapproval conditions in this entry")
    for c in codes:
        if not c or c in ("PA", "ST", "QL"):
            continue
        if united_plan and c.startswith(
            ("Maximum quantity", "Benefit maximum", "$0 Copay")
        ):
            notes.append(c)
        elif united_plan and c in {"SP", "MME", "7D"}:
            notes.append(
                {
                    "SP": "Specialty medication",
                    "MME": "Morphine milligram equivalent limit",
                    "7D": "7-day limit",
                }[c]
            )
        else:
            notes.append(NOTES[c])
    return tier, flags, " · ".join(notes)


def add(cache, out, root, mapping):
    plans = {}
    for path in (root / "data/CO27").glob("*.json"):
        obj = json.loads(path.read_bytes())
        for p in obj["plans"]:
            pid = p["id"]
            if pid[:7] in DOCUMENTS:
                if (
                    obj["year"] != 2027
                    or p["links"]["Drug list"] != DOCUMENTS[pid[:7]][1]
                ):
                    raise ValueError("Review Colorado drug source for " + pid)
                plans[pid] = pid[:7]
    files = set()
    for prefix, (count, _, url, digest, expected) in DOCUMENTS.items():
        ids = [pid for pid in plans if plans[pid] == prefix]
        if len(ids) != count or mapping.keys() & set(ids):
            raise ValueError("Review Colorado plans for " + prefix)
        path = cache / "colorado" / (prefix + ".pdf")
        if url == UHC and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["node", Path(__file__).with_name("national_uhc_co.cjs"), url, path],
                check=True,
            )
        else:
            fetch(path, url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated Colorado drug list " + url)
        rules = {}
        rows = []
        with pdfplumber.open(path) as pdf:
            for name, tier, codes in {ANTHEM: anthem, ACCESS: access, UHC: united}[url](
                pdf
            ):
                rows.append(
                    [
                        name,
                        rules.setdefault(
                            rule(name, tier, codes, url == UHC), len(rules)
                        ),
                        "",
                    ]
                )
        if len(rows) != expected:
            raise ValueError((prefix, len(rows)))
        data = {
            "year": 2027,
            "sources": [url],
            "rules": list(rules),
            "rows": sorted(rows),
        }
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        files.add(key)
        mapping.update(dict.fromkeys(sorted(ids), key))
    return files

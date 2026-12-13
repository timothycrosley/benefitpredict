"""January 2027 individual lists for Rhode Island's two marketplace issuers."""

import hashlib
import json
import re
from collections import Counter

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

BLUE = "Blue Cross & Blue Shield of Rhode Island"
NH = "Neighborhood Health Plan of Rhode Island"
SOURCES = {
    BLUE: (
        "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_RI_5T_Direct_HIM.pdf",
        "4a2c47a3c01ff2622d618e8cfcf4bb0fb7eba65668100d252d9e98febe88bcd7",
        "blue",
        12,
        3050,
    ),
    NH: (
        "https://www.caremark.com/content/dam/enterprise/headless/caremark/cmk/en/assets/clinical/drug-lists-client/ltr-n/NHPRI_6T_Formulary_OE.pdf",
        "c1bb2988b9d14611d0543dfb3a425e283991633fa218392528ef8830c9b44e9e",
        "nh",
        6,
        3880,
    ),
}


def blue(pdf):
    rows = []
    for page in pdf.pages[6:94]:
        table = page.extract_table()
        if len(table[0]) != (8 if page.page_number == 94 else 16):
            raise ValueError(page.page_number)
        for offset in range(0, len(table[0]), 8):
            for line in table:
                title, tier, *marks = line[offset : offset + 8]
                if tier is None:
                    continue
                title = " ".join(title.split())
                if not tier:
                    if not rows or any(marks):
                        raise ValueError(line)
                    rows[-1][0] += " " + title
                    continue
                if tier == "4\nmg-" and title.startswith("VELIVET-"):
                    title = title.replace("0.025 mg", "0.025mg-mg")
                    tier = "4"
                if (
                    tier == "5\n&84"
                    and title.startswith("ORENITRAM TITRATION KIT")
                    and marks[:2] == ["•\nx1", "•\nmg"]
                ):
                    tier = "5"
                    title += " & 84 x 1 mg"
                    marks[:2] = ["•", "•"]
                if tier not in ("1", "2", "3", "4", "5", "F", "A") or set(marks) - {
                    "",
                    "•",
                }:
                    raise ValueError(line)
                specialty, pa, st, ql, aca, limited = marks
                flags = "".join("1" if b else "0" for b in (pa, st, ql))
                notes = [
                    msg
                    for b, msg in [
                        (specialty, "Specialty"),
                        (aca or tier == "A", "Check preventive benefit"),
                        (limited, "Limited distribution"),
                    ]
                    if b
                ]
                notes.append(f"PDF page {page.page_number}")
                label = {
                    "A": "Conditional preventive benefit",
                    "F": "Fertility benefit",
                }.get(tier, "Tier " + tier)
                rows.append([title, (label, flags, " · ".join(notes))])
        page.close()
    return rows


def neighborhood(p):
    words = p.extract_words()
    lines = sorted(r["top"] for r in p.horizontal_edges if r["width"] > 400)
    for w in words:
        if not (
            345 < w["x0"] < 396
            and w["text"] == "Tier"
            and w["top"] > 61
            and w["top"] < 710
        ):
            continue
        if w["x0"] > 367:
            continue
        end = min([y for y in lines if y > w["top"]] + [712])
        row = [z for z in words if w["top"] - 2 < z["top"] < end]
        yield [
            " ".join(z["text"] for z in row if lo <= z["x0"] < hi)
            for lo, hi in [(90, 339), (339, 406), (406, 557)]
        ]


def caremark(pdf):
    rows = []
    for page in pdf.pages[2:135]:
        for name, tier, notes in neighborhood(page):
            if not name or not re.fullmatch("Tier [0-6]", tier):
                raise ValueError((name, tier))
            flags = "".join(
                "1" if re.search(r"\b" + k + r"\b", notes) else "0"
                for k in ("PA", "ST", "QL")
            )
            if "PA**" in notes:
                flags = "?" + flags[1:]
                notes += " · Preapproval if step not met"
            if tier == "Tier 0":
                tier = "Preventive benefit"
            rows.append(
                [
                    name,
                    (
                        tier,
                        flags,
                        " · ".join(
                            filter(None, [notes, f"PDF page {page.page_number}"])
                        ),
                    ),
                ]
            )
        page.close()
    return rows


def add(cache, out, root, mapping):
    files = set()
    plans = {}
    for path in (root / "data/RI27").glob("*.json"):
        county = json.loads(path.read_bytes())
        if county["year"] != 2027:
            raise ValueError(path)
        for p in county["plans"]:
            if p["issuer"] == BLUE and "Direct" not in p["name"]:
                raise ValueError(p["name"])
            plans[p["id"]] = p["issuer"]
    if (
        Counter(plans.values()) != {issuer: spec[3] for issuer, spec in SOURCES.items()}
        or mapping
    ):
        raise ValueError("Review Rhode Island insurers")
    for issuer, (url, digest, filename, n, count) in SOURCES.items():
        path = fetch(cache / "ri" / (filename + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review changed document " + url)
        with pdfplumber.open(path) as pdf:
            values = blue(pdf) if issuer == BLUE else caremark(pdf)
        if len(values) != count:
            raise ValueError((issuer, len(values)))
        rules = {}
        rows = sorted(
            [name, rules.setdefault(info, len(rules)), ""] for name, info in values
        )
        data = {"year": 2027, "sources": [url], "rules": list(rules), "rows": rows}
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        files.add(key)
        mapping.update(
            dict.fromkeys(sorted(pid for pid, v in plans.items() if v == issuer), key)
        )
    return files

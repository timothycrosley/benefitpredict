"""California individual-market formulary schedules, reviewed for 2027."""

import hashlib
import itertools
import json
import re

import pdfplumber

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

# Pin both the layout and the list of applicable individual products.
SOURCES = [
    (
        "70285CA",
        "https://blueshieldca.adaptiverx.com/web/pdf?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B683C1D79F2340020A3",
        "1ac4ccbcd226d879662a372adb57db8f25fd9e06ebde168235af8bedca57a7df",
        16,
        182,
        3353,
    ),
    (
        "40513CA",
        "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/formularies/ca/commercial-marketplace-formulary-ca-en-2027-drug-formulary.pdf",
        "bcd53fc94d6dcb82ca0cb9c39dbebf897bf2124b2238bc3834f18fa165727b3d",
        12,
        107,
        3322,
    ),
]


def cells(kaiser, page):
    # Group by the printed horizontal rules. Tier and name baselines can be
    # different, and both names and restrictions can wrap over several lines.
    b, c = (335, 384) if kaiser else (264, 369)
    lines = sorted(
        {
            e["top"]
            for e in page.edges
            if (
                e["x0"] < 36 and e["width"] > 300
                if kaiser
                else e["x0"] == 40 and e["width"] > 200
            )
        }
    )
    words = page.extract_words()
    for top, bottom in itertools.pairwise(lines):
        if bottom - top < 10:
            continue
        name, tier, limits = (
            " ".join(
                w["text"]
                for w in words
                if top <= w["top"] < bottom and low <= w["x0"] < high
            )
            for low, high in [(0, b), (b, c), (c, 612)]
        )
        if re.fullmatch(r"(?:tier )?[1-4]", tier):
            assert name
            yield name, "Tier " + tier[-1], limits


def product_name(name):
    # Single generic, single strength, explicit oral dosage form only.
    match = re.fullmatch(
        r"([a-z]+) (tabs?|caps?|cpdr|cap delayed release) ([0-9]+(?:[.][0-9]+)?) mg",
        name,
    )
    if match:
        ingredient, form, strength = match.groups()
        kind = "Tablet" if form.startswith("tab") else "Capsule"
        release = "Delayed Release " if form in ("cpdr", "cap delayed release") else ""
        return f"{ingredient} {strength} MG {release}Oral {kind}"
    pantoprazole = re.fullmatch(
        r"pantoprazole sodium (?:ec tab (20|40) mg \(base equiv\)|tbec (20|40) mg)",
        name,
    )
    if pantoprazole:
        return f"pantoprazole {pantoprazole[1] or pantoprazole[2]} MG Delayed Release Oral Tablet"


def rule(kaiser, tier, limits):
    tokens = set(re.findall(r"\b[A-Z]+\d?\b", limits))
    # Kaiser's legend does not provide PA or ST fields.
    flags = (
        "??"
        if kaiser
        else "".join("1" if key in tokens else "0" for key in ("PA", "ST"))
    )
    flags += "1" if tokens.intersection({"QL", "QLC"}) else "0"
    if "MB" in tokens:
        tier = "Medical benefit · " + tier
    elif tokens.intersection({"PREV", "ACA"}):
        tier = "Check preventive benefits · " + tier
    return tier, flags, limits


def publish(cache, root, out):
    products = json.loads((root / "rx/products.json").read_bytes())["products"]
    codes = {}
    for code, (name, _, _) in products.items():
        codes[name] = code if name not in codes else ""
    plans = {
        p["id"]: p
        for f in (root / "data/CA27").glob("*.json")
        for p in json.loads(f.read_bytes())["plans"]
    }
    mapping = {}
    for index, (prefix, url, digest, start, end, count) in enumerate(SOURCES):
        path = fetch(cache / "ca" / f"{index}.pdf", url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated California formulary " + url)
        rows = []
        rules = {}
        with pdfplumber.open(path, pages=range(start, end + 1)) as doc:
            for page in doc.pages:
                for name, tier, limits in cells(index, page):
                    info = rule(index, tier, limits)
                    ref = rules.setdefault(info, len(rules))
                    code = codes.get(product_name(name), "") if info[0] == tier else ""
                    rows.append([name, ref, code])
                page.close()
        assert len(rows) == count
        data = (
            json.dumps(
                {
                    "year": 2027,
                    "sources": [url],
                    "rules": list(rules),
                    "rows": sorted(rows),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n"
        )
        key = hashlib.sha256(data.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(data)
        for pid, p in plans.items():
            if pid.startswith(prefix):
                assert p["issuer"] in (
                    ("Kaiser",) if index else ("Blue Shield PPO", "Blue Shield HMO")
                )
                mapping[pid] = key
    assert len(mapping) == 85
    (out / "CA.json").write_text(
        json.dumps(mapping, sort_keys=True, separators=(",", ":")) + "\n"
    )
    return mapping

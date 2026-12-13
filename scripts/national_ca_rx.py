"""California individual-market formulary schedules, reviewed for 2027."""

import hashlib
import itertools
import json
import re

import pdfplumber

if __package__:
    from .national_ca_individual import add
    from .national_sbc import fetch
else:
    from national_ca_individual import add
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
    (
        "67138CA",
        "https://www.healthnet.com/content/dam/centene/healthnet/pdfs/general/ca/pharmacy/hn-ambetter-essential-drug-list-2027.pdf",
        "74b3dc83392c9eec792b3780570865164e06218e0d260d824dcd5edba973dedf",
        15,
        113,
        3162,
    ),
]
ISSUERS = {
    "70285CA": {"Blue Shield PPO", "Blue Shield HMO"},
    "40513CA": {"Kaiser"},
    "67138CA": {"Health Net PPO", "Health Net HMO"},
}


def health_net_cells(page):
    # Two independent tables per page. Only centered digits in the gray
    # tier column count. The SGLT2 heading also has a standalone numeral.
    words = page.extract_words()
    for start in (30, 309):
        lines = sorted(
            e["top"]
            for e in page.edges
            if e["object_type"] == "line"
            and abs(e["x0"] - start) < 1
            and e["width"] > 100
        )
        for top, bottom in itertools.pairwise(lines):
            name, tier, limits = (
                " ".join(
                    w["text"]
                    for w in words
                    if top <= w["top"] < bottom and low <= w["x0"] - start < high
                )
                for low, high in [(0, 148), (164, 167), (188, 275)]
            )
            if re.fullmatch("[1-5]", tier):
                assert name
                yield name, "Tier " + tier, limits


def strengths(name):
    match = re.fullmatch(
        r"([a-z]+) (TABS|CAPS|CPDR) (\d+(?:\.\d+)? MG(?:, \d+(?:\.\d+)? MG)*)", name
    )
    if not match:
        return [name]
    return [
        f"{match[1]} {match[2].lower()} {dose.lower()}" for dose in match[3].split(", ")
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


def health_net_rule(name, tier, limits):
    tier, flags, note = rule(False, tier, limits)
    tokens = set(re.findall(r"\b[A-Z]+\b", limits))
    if "PV" in tokens or tier == "Tier 5":
        tier = "Check preventive benefits · " + tier
    elif "AC" in tokens:
        tier = "Check anti-cancer drug limits · " + tier
    elif "Medical Benefit" in limits:
        tier = "Medical benefit · " + tier
    if "AL" in tokens and flags[0] == "0":
        flags = "?" + flags[1:]
    if re.search(
        r"max (?:fill|supply)|per fill|limited to|per season|tests per month", limits
    ):
        flags = flags[:2] + "1"
    if not re.search(r"\d", name):
        note = "Strength unspecified" + (" · " + note if note else "")
    return tier, flags, note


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
        source_count = 0
        health_net = prefix == "67138CA"
        kaiser = prefix == "40513CA"
        with pdfplumber.open(path, pages=range(start, end + 1)) as doc:
            for page in doc.pages:
                entries = health_net_cells(page) if health_net else cells(kaiser, page)
                for name, tier, limits in entries:
                    source_count += 1
                    info = (
                        health_net_rule(name, tier, limits)
                        if health_net
                        else rule(kaiser, tier, limits)
                    )
                    ref = rules.setdefault(info, len(rules))
                    for label in strengths(name) if health_net else [name]:
                        code = (
                            codes.get(product_name(label), "")
                            if info[0] == tier
                            else ""
                        )
                        rows.append([label, ref, code])
                page.close()
        assert source_count == count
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
                assert p["issuer"] in ISSUERS[prefix]
                mapping[pid] = key
    assert len(mapping) == 146
    add(cache, out, plans, products, mapping)
    (out / "CA.json").write_text(
        json.dumps(mapping, sort_keys=True, separators=(",", ":")) + "\n"
    )
    return mapping

"""Reviewed 2027 Colorado marketplace formularies, with exact oral product matches."""

import hashlib
import json
import re

import pdfplumber

if __package__:
    from .national_kaiser_rx import matched_strengths
    from .national_pdf_rules import rule
    from .national_sbc import fetch
    from .national_uhc_rx import download, oral_prices, united
else:
    from national_kaiser_rx import matched_strengths
    from national_pdf_rules import rule
    from national_sbc import fetch
    from national_uhc_rx import download, oral_prices, united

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


def retail_product(name):
    # Require a single plain generic and explicit strength. Do not infer
    # release type, salt equivalence, combinations or doses omitted by a list.
    name = re.sub(r" \([A-Z]+ equiv\)(?: \(QL=[^()]+\))?$", "", name)
    match = re.fullmatch(r"([a-z]+) (tab|cap|tablet|capsule) ([0-9.]+)mg", name)
    if match:
        form = "tablet" if match[2].startswith("tab") else "capsule"
        return f"{match[1]} {match[3]} mg oral {form}"
    return None


def add(cache, out, root, mapping):
    prices = oral_prices(root)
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
        if url == UHC:
            download(path, url)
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
                        prices.get(retail_product(name), "")
                        if re.fullmatch(r"Tier [1-5]", tier)
                        else "",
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
        if url == ANTHEM:
            products = json.loads((root / "rx/products.json").read_bytes())["products"]
            data["strengths"] = matched_strengths(
                data["rows"],
                data["rules"],
                products,
                {f"Tier {i}" for i in range(1, 6)},
            )
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        files.add(key)
        mapping.update(dict.fromkeys(sorted(ids), key))
    return files

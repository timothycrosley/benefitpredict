"""UnitedHealthcare state-specific exchange drug directories, 2027."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pdfplumber

DOCUMENTS = {
    "MD": (
        "Maryland",
        "72375MD",
        9,
        "https://www.uhc.com/content/dam/uhcdotcom/en/ifp/pdls/IFP_M58661-MD_UHC_IFP_PY27_PDL_v2.pdf",
        "ad3844d720c264788d6f55b1c3308bd5109d62aa8aca4b675eea6c5b15477c8e",
        2049,
    ),
    "NJ": (
        "New Jersey",
        "NJ27-",
        6,
        "https://www.uhc.com/content/dam/uhcdotcom/en/ifp/pdls/IFP_M58661-NJ_UHC_IFP_PY27_PDL_v2.pdf",
        "da5968aab538c78d13593dc85f2917fc9b6bf5e61225cfb0807788283d8ec17e",
        2089,
    ),
    "NY": (
        "New York",
        "54235NY",
        11,
        "https://www.uhc.com/content/dam/uhcdotcom/en/ifp/pdls/NY-UHC-IFP-PY27-PDL.pdf",
        "580863a41b22173a59240fdd48703f8e902356526ce27eabe803612b9fd05f4c",
        4046,
    ),
}


def download(path, url):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["node", Path(__file__).with_name("national_uhc.cjs"), url, path],
            check=True,
        )


def united(pdf, state="CO"):
    # Tier shading provides the row boundaries on both halves of each page.
    ny = state == "NY"
    start, end = {"NY": (11, 128), "MD": (8, 35), "NJ": (8, 35), "CO": (8, 86)}[state]
    for page in pdf.pages[start:end]:
        words = page.extract_words(x_tolerance=1.5, y_tolerance=1)
        digits = [
            w["text"]
            for w in words
            if (
                419 < w["x0"] < 445
                if ny
                else 203 < w["x0"] < 227 or 480 < w["x0"] < 505
            )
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
                and (ny or x - 158 <= w["x0"] < x + 104)
            ]
            name = " ".join(
                w["text"] for w in line if (220 if ny else 0) <= w["x0"] < x
            )
            tier = " ".join(w["text"] for w in line if x <= w["x0"] < x + 27)
            note = " ".join(w["text"] for w in line if x + 27 <= w["x0"])
            if (name, tier) in {
                ("Drug name", "Tier"),
                ("Generic name", "Tier"),
                ("Antivirals", ""),
                ("Molecular Target Inhibitors", ""),
                ("Immunological Agents, Other", ""),
            }:
                continue
            if not name or not re.fullmatch("[1-5]", tier):
                raise ValueError((page.page_number, name, tier))
            rows += 1
            if ny:
                # Preserve the two names from the same row. Do not infer a
                # separate tier for a specific brand or its substitution.
                brand = " ".join(w["text"] for w in line if w["x0"] < 220)
                if not brand:
                    raise ValueError(name)
                name = brand + " · " + name
            yield (
                name.replace(" .", "."),
                "Tier " + tier,
                [
                    v.strip()
                    for v in note.replace(" .", ".")
                    .replace("QL Maximum", "QL; Maximum")
                    .split(";")
                ],
            )
        if rows != len(digits) or not rows:
            raise ValueError("Check UHC tier column on page " + str(page.page_number))
        page.close()


def product_name(name):
    """Require an unambiguous generic, single strength, unit and oral form."""
    # DailyMed 03dea010-4bae-43ab-893e-9bbddb58062d lists the base
    # equivalents as pantoprazole delayed release oral tablets.
    for mg in (20, 40):
        if (
            name
            == f"PANTOPRAZOLE TAB {mg}MG · pantoprazole sodium ec tab {mg} mg (base equiv)"
        ):
            return f"pantoprazole {mg} mg delayed release oral tablet"
    ny = re.fullmatch(
        r"([A-Z]+) (TAB|CAP) ([0-9.]+)MG · ([a-z]+) (tab|cap) ([0-9.]+) mg", name
    )
    if ny and tuple(x.lower() for x in ny.groups()[:3]) == ny.groups()[3:]:
        form = "tablet" if ny[2] == "TAB" else "capsule"
        return f"{ny[4]} {ny[6]} mg oral {form}"
    generic = re.fullmatch(r"([a-z]+) oral (tablet|capsule) ([0-9.]+) mg", name)
    if generic:
        return f"{generic[1]} {generic[3]} mg oral {generic[2]}"
    return None


def oral_prices(root):
    products = json.loads((root / "rx/products.json").read_bytes())["products"]
    prices = {}
    for code, (title, _, unit) in products.items():
        if unit in ("tablet", "capsule") and title.lower().endswith(" oral " + unit):
            key = title.lower()
            prices[key] = code if key not in prices else ""
    return prices


def add(cache, out, root, mapping):
    if __package__:
        from .national_pdf_rules import rule
    else:
        from national_pdf_rules import rule

    prices = oral_prices(root)
    files = set()
    for state, (market, prefix, count, url, digest, expected) in DOCUMENTS.items():
        ids = set()
        for path in (root / "data" / (state + "27")).glob("*.json"):
            obj = json.loads(path.read_bytes())
            for p in obj["plans"]:
                if p["issuer"] == "UnitedHealthcare":
                    if obj["year"] != 2027 or not p["id"].startswith(prefix):
                        raise ValueError("Review UHC plan " + p["id"])
                    ids.add(p["id"])
        if state == "NJ" and ids != {
            "NJ27-" + n
            for n in ["127775", "128936", "72960", "73868", "58628", "60358"]
        }:
            raise ValueError(ids)
        if len(ids) != count or ids.intersection(mapping[state]):
            raise ValueError("Review UHC product IDs for " + state)
        path = cache / "uhc27" / (state + ".pdf")
        download(path, url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review updated formulary " + url)
        rules = {}
        rows = []
        with pdfplumber.open(path) as pdf:
            cover = " ".join(pdf.pages[0].extract_text().split())
            if (
                market + " Individual & Family plans 2027 Prescription Drug List"
                not in cover
            ):
                raise ValueError(cover)
            if state == "NY":
                # The cover and product list identify NY even though the PDF
                # metadata contains a different title.
                links = " ".join(p.extract_text() for p in pdf.pages[4:9])
                if not ids <= set(
                    re.findall(r"sbc[.](54235NY[0-9]{7})-01[.]en[.]2027", links)
                ):
                    raise ValueError("Check New York plan IDs in formulary")
            for name, tier, codes in united(pdf, state):
                label, flags, note = rule(name, tier, codes, True)
                if state == "NY" and tier == "Tier 4":
                    note = (
                        note + " · " if note else ""
                    ) + "Tier 4 is not defined in the cost table. Confirm your share."
                rows.append(
                    [
                        name,
                        rules.setdefault((label, flags, note), len(rules)),
                        prices.get(product_name(name), ""),
                    ]
                )
        if len(rows) != expected:
            raise ValueError((state, len(rows)))
        raw = (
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
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        files.add(key)
        mapping[state].update(dict.fromkeys(sorted(ids), key))
    return files

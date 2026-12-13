"""Use only individually listed Horizon products and the dated AmeriHealth delta."""

import hashlib
import json

import pdfplumber

if __package__:
    from .national_ibx_rx import change
    from .national_sbc import fetch
else:
    from national_ibx_rx import change
    from national_sbc import fetch

HORIZON = "https://www.myprime.com/content/dam/prime/memberportal/WebDocs/2027/Formularies/HIM/2027_NJ_3T_HealthInsuranceMarketplace.pdf"
AMERI = "https://www.amerihealth.com/pdfs/providers/pharmacy_information/value/ah-value-individual-family-formulary-changes-1-2027.pdf"
SOURCES = {
    "Horizon": (
        HORIZON,
        "5cb0929f272cd2c025bdb0de973321ece13b8804bb24a12f04d22c4a211ce4fb",
    ),
    "AmeriHealth": (
        AMERI,
        "bdb3016a311076a4e9daeec7901ad86eeee14d83972659493d5067ca4ed8c52d",
    ),
}


def horizon(path):
    rows = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[11:99]:
            table = page.extract_table()
            for offset in (0, 7):
                for row in table:
                    name, tier, *flags = row[offset : offset + 7]
                    if tier is None:
                        continue
                    title = " ".join(name.split())
                    if not tier:
                        # A wrapped drug name can continue at the top of the next column.
                        if any(flags) or not rows:
                            raise ValueError(row)
                        rows[-1][0] += " " + title
                        continue
                    # Two long names cross into the next columns in the January PDF.
                    if title.startswith("VELIVET-") and tier == "3\ng-":
                        tier = "3"
                        title = title.replace("0.025m mg", "0.025mg-mg")
                    if (
                        title.startswith("ORENITRAM TITRATION KIT")
                        and tier == "3\n84x"
                        and flags[0] == "•\n1mg"
                    ):
                        tier = "3"
                        title += "84x1mg"
                        flags[0] = "•"
                    if tier not in ("1", "2", "3", "A") or set(flags) - {"", "•"}:
                        raise ValueError(row)
                    pa, ql, specialty, aca, limited = flags
                    details = []
                    if specialty:
                        details.append("Specialty")
                    if aca or tier == "A":
                        details.append("ACA eligibility applies")
                    if limited:
                        details.append("Limited distribution")
                    details.append(f"PDF page {page.page_number}")
                    label = "Tier " + tier
                    # The guide does not publish a step-therapy column.
                    rows.append(
                        [
                            title,
                            (
                                label,
                                f"{int(bool(pa))}?{int(bool(ql))}",
                                " · ".join(details),
                            ),
                        ]
                    )
            page.close()
    if len(rows) != 2878:
        raise ValueError(len(rows))
    return rows


def amerihealth_changes(path):
    entries = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:28]:
            (table,) = page.extract_tables()
            if table[0][2] != "New Tier and Edit" or table[0][-1] != "Effective\nDate":
                raise ValueError(page.page_number)
            for name, _, new, _, _, _, day in table[1:]:
                if day != "01/01/27":
                    continue
                new = " ".join(new.split())
                # SP* is conditional on a plan having specialty cost sharing.
                category = new.partition(" + ")[0]
                specialty = category.endswith("/SP*")
                if specialty:
                    new = new.replace("/SP*", "", 1)
                name, (tier, flags, note) = change(
                    " ".join(name.split()), new, page.page_number
                )
                if specialty:
                    tier += " · Specialty if applicable"
                entries.append([name, (tier, flags[0] + "?" + flags[2], note)])
            page.close()
    if len(entries) != 258:
        raise ValueError(len(entries))
    return entries


def add(cache, out, us, mapping):
    plans = {
        p["id"]: p
        for f in (us / "data/NJ27").glob("*.json")
        for p in json.loads(f.read_bytes())["plans"]
    }
    keys = set()
    for issuer, (url, digest) in SOURCES.items():
        path = fetch(cache / ("nj-" + issuer + ".pdf"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Review " + url)
        roster = {pid for pid, p in plans.items() if p["issuer"] == issuer}
        if issuer == "Horizon":
            # The small group roster lists OMNIA Silver HSA. The individual
            # roster instead names Silver Saver HSA. Do not silently equate them.
            with pdfplumber.open(path) as pdf:
                text = " ".join(pdf.pages[8].extract_text().split())
            individual = text.split("INDIVIDUAL MARKET ARE:")[1].split(
                "THE APPLICABLE PRODUCTS FOR THE SMALL GROUP"
            )[0]
            names = {name.strip() for name in individual.split(",")}
            roster = {
                pid
                for pid in roster
                if plans[pid]["name"].removeprefix("Horizon ").upper() in names
            }
            if len(roster) != 8:
                raise ValueError(roster)
            entries = horizon(path)
        else:
            if len(roster) != 11 or not all(
                plans[pid]["name"].startswith("IHC ") for pid in roster
            ):
                raise ValueError(roster)
            entries = amerihealth_changes(path)
        if roster.intersection(mapping):
            raise ValueError("Conflicting NJ lists")
        rules = {}
        rows = sorted(
            [name, rules.setdefault(rule, len(rules)), ""] for name, rule in entries
        )
        data = {"year": 2027, "sources": [url], "rows": rows, "rules": list(rules)}
        if issuer == "AmeriHealth":
            data["partial"] = "AmeriHealth · January 2027 changes only"
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        key = hashlib.sha256(raw.encode()).hexdigest()[:16]
        (out / (key + ".json")).write_text(raw)
        mapping.update(dict.fromkeys(sorted(roster), key))
        keys.add(key)
    return keys

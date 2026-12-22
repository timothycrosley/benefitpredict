"""Massachusetts 2027 Connector products and ConnectorCare schedules."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_sbc import fetch

PRODUCTS = "https://www.mass.gov/doc/coverages-available-for-individuals-and-small-groups-effective-on-or-after-january-1-2027/download"
GUIDE = "https://betterhealthconnector.com/wp-content/uploads/ConnectorCare-Shopping-Guide-2027-ENG.pdf"
CARRIERS = {
    2: "Blue Cross Blue Shield of Massachusetts",
    4: "WellSense",
    5: "Fallon Health",
    6: "Harvard Pilgrim",
    7: "Harvard Pilgrim",
    10: "Health New England",
    12: "Mass General Brigham",
    13: "Mass General Brigham",
    15: "Tufts Health Direct",
    16: "UnitedHealthcare",
}


def reviewed(cache, name, url, digest):
    path = fetch(cache / name, url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Review changed Massachusetts source {name}")
    return subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)


def products(raw):
    result = {}
    for page, text in enumerate(raw.split("\f"), 1):
        for row in text.splitlines():
            if "YES" not in row:
                continue
            cells = re.split(r"\s{2,}", row.strip())
            name, metal, flag = cells[0], cells[-2], cells[-1]
            # Connector small-group-only flags and footnote 8 (individual
            # off-exchange access only). Exclude explicitly named group rows.
            if (
                flag
                in {
                    "YES1",
                    "YES2",
                    "YES8",
                    "YES9",
                    "YES13",
                    "YES15",
                    "YES17",
                    "YES19",
                    "YES21",
                    "YES23",
                    "YES26",
                    "YES29",
                    "YES30",
                }
                or "Small Group" in name
            ):
                continue
            if flag not in {
                "YES",
                "YESii",
                "YES3",
                "YES12",
                "YES16",
                "YES¹⁶",
                "YES24",
                "YES25",
                "YES28",
            }:
                raise ValueError(row)
            result.setdefault(CARRIERS[page], []).append(
                [name.removesuffix("ii"), metal.removesuffix("ii"), page]
            )
    if list(map(len, result.values())) != [6, 6, 6, 8, 9, 10, 6, 6]:
        raise ValueError("Review Massachusetts Connector product flags")
    return result


# Shopping guide, page 4, order preserved. A trailing ' drugs' selects
# the independent prescription spending limit in estimateCare.
SERVICES = [
    "Eligible preventive care",
    "Primary care",
    "Specialist",
    "Behavioral health office visit",
    "Rehabilitative speech therapy",
    "Rehabilitative physical or occupational therapy",
    "Emergency room",
    "Urgent care",
    "Outpatient surgery",
    "Inpatient hospital services",
    "MRI or CT scan",
    "Lab tests",
    "Diagnostic X-ray",
    "Skilled nursing facility",
    "Generic drugs",
    "Preferred brand drugs",
    "Non-preferred brand drugs",
    "Specialty drugs",
]


def schedules(raw):
    prices = [
        int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", raw.split("\f")[3])
    ]
    if len(prices) != 13 + 2 * len(SERVICES) or prices[:13] != [
        0,
        55,
        107,
        158,
        242,
        750,
        1500,
        1500,
        3000,
        500,
        1000,
        750,
        1500,
    ]:
        raise ValueError("Review ConnectorCare guide")
    plans = []
    for i, name in enumerate(("2A and 2B", "3A, 3B and 3C")):
        med, rx = 5 + 2 * i, 9 + 2 * i
        plans.append(
            {
                "name": "ConnectorCare " + name,
                "types": ["2A", "2B"] if i == 0 else ["3A", "3B", "3C"],
                "source": GUIDE + "#page=4",
                "ded": [0],
                "max": [prices[med], prices[rx]],
                "family": {
                    "ded": [[0, 0]],
                    "max": [prices[med : med + 2], prices[rx : rx + 2]],
                },
                "benefits": {
                    service: f"${price}" if price else "No Charge"
                    for service, price in zip(
                        SERVICES, prices[13 + i :: 2], strict=True
                    )
                },
            }
        )
    return plans, dict(zip(("2A", "2B", "3A", "3B", "3C"), prices[:5], strict=True))


# Copay and coinsurance have separate network tiers in the variance sheets.
COLUMNS = [
    ("Primary Care Visit", "Primary care"),
    ("Specialist Visit", "Specialist"),
    ("Urgent Care", "Urgent care"),
    ("Emergency Room", "Emergency room"),
    ("Mental/Behavioral Health Outpatient", "Outpatient mental health"),
    ("Generic Drugs", "Generic drugs"),
    ("Preferred Brand Drugs", "Preferred brand drugs"),
    ("Non-Preferred Brand Drugs", "Non-preferred brand drugs"),
    ("Specialty Drugs", "Specialty drugs"),
    ("Imaging", "MRI or CT scan"),
    ("Preventive", "Eligible preventive care"),
    ("Laboratory", "Lab tests"),
    ("X-rays", "Diagnostic X-ray"),
]


def product_key(name):
    name = (
        name.split(": ")[-1].removesuffix(" – Individual").removeprefix("Tufts Health ")
    )
    return re.sub(r"\W", "", name).lower()


def tier_one(rows, start):
    """Find both first-tier columns within this benefit's grouped heading."""
    columns = {}
    kind = ""
    for j in range(start, min(len(rows[1]), len(rows[2]))):
        if j > start and j < len(rows[0]) and rows[0][j]:
            break
        if rows[1][j]:
            kind = str(rows[1][j]).strip().lower()
        if str(rows[2][j]).strip() == "In Network (Tier 1)" and kind in ("copay", "coinsurance"):
            if kind in columns:
                raise ValueError(f"Ambiguous first tier at {start}")
            columns[kind] = j
    if len(columns) != 2:
        raise ValueError(f"Missing first tier at {start}")
    return columns["copay"], columns["coinsurance"]


def copay_amount(value):
    if isinstance(value, (float, int)):
        if not 0 <= value < float("inf"):
            raise ValueError(value)
        return f"${value:g}" if value else "No Charge"
    if value in ("", "Not Applicable"):
        return None
    if not re.fullmatch(r"(No Charge|\$\d+\.00 Copay)( after deductible)?", value):
        raise ValueError(value)
    return value.replace(".00 Copay", "")


def copay(value, coinsurance):
    amount = copay_amount(value)
    if coinsurance in ("", "Not Applicable"):
        return amount
    if coinsurance == "No Charge":
        if amount not in (None, "No Charge"):
            raise ValueError((amount, coinsurance))
        return "No Charge"
    if isinstance(coinsurance, (int, float)):
        percent, suffix = coinsurance * 100, ""
    else:
        match = re.fullmatch(r"(\d+(?:\.\d+)?)% Coinsurance( after deductible)?", coinsurance)
        if not match:
            raise ValueError(coinsurance)
        percent, suffix = float(match[1]), match[2] or ""
    if not 0 <= percent <= 100:
        raise ValueError(coinsurance)
    share = f"{percent:g}%{suffix}"
    return share if amount is None else f"Copay {amount}, coinsurance {share}"


def individual(cache, catalog):
    from python_calamine import CalamineWorkbook

    plans = []
    for index, (issuer, products) in enumerate(catalog.items()):
        if issuer == "UnitedHealthcare":
            continue  # Submitted names and amounts conflict with the directory.
        url, digest = FILINGS[index]
        path = fetch(cache / (url.split("/")[-2] + ".xlsx"), url)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Review changed filing for {issuer}")
        book = CalamineWorkbook.from_path(str(path))
        directory = {(product_key(name), metal): name for name, metal, _ in products}
        for sheet in book.sheet_names:
            if not sheet.startswith("Cost Share Variances"):
                continue
            package = book.get_sheet_by_name(
                sheet.replace("Cost Share Variances", "Benefits Package")
            ).to_python()
            if package[3][1] != "Individual":
                continue
            rows = book.get_sheet_by_name(sheet).to_python()
            for row in rows[3:]:
                if not str(row[0]).endswith("-01") or row[2] == "Catastrophic":
                    continue
                metal = row[2].removeprefix("Expanded ")
                name = directory[product_key(row[1]), metal]
                if row[7] != "Yes" or row[10] != "No" or row[6] not in ("Yes", "No"):
                    raise ValueError(row[:12])
                benefits = {}
                for prefix, label in COLUMNS:
                    matches = [
                        j for j, v in enumerate(rows[0]) if str(v).startswith(prefix)
                    ]
                    if len(matches) != 1:
                        raise ValueError((prefix, matches))
                    flat, percentage = tier_one(rows, matches[0])
                    price = copay(row[flat], row[percentage])
                    if price:
                        benefits[label] = price
                plans.append(
                    {
                        "issuer": issuer,
                        "name": name,
                        "metal": metal,
                        "id": row[0],
                        "source": url,
                        "sheet": sheet,
                        "ded": [int(row[69])]
                        if row[6] == "Yes"
                        else [int(row[49]), int(row[59])],
                        "max": [int(row[41])],
                        "benefits": benefits,
                    }
                )
    if len(plans) != 40 or len({(p["issuer"], p["name"]) for p in plans}) != 40:
        raise ValueError("Review Massachusetts individual plan matches")
    return plans


FILINGS = {
    0: (
        "https://www.mass.gov/doc/bcbsma-plan-and-benefit-template-3-for-2027/download",
        "a045ec78797dce06c3e99cd71990509e802271870886690595d204743949ec67",
    ),
    1: (
        "https://www.mass.gov/doc/wellsense-plan-and-benefit-template-1-for-2027/download",
        "141759542a0323b80a899d7c2cd70610989144612d86942d21242a9bc54fb164",
    ),
    2: (
        "https://www.mass.gov/doc/fchp-plan-and-benefit-template-1-for-2027/download",
        "09d292e7c01164f41d41fc37b558d2be57b7311071e710855d47cc117f42c167",
    ),
    3: (
        "https://www.mass.gov/doc/hphc-plan-and-benefit-template-1-for-2027/download",
        "8a9d3506b955c95ee675698972bcd5101e1240858e2972e56fae9884acf244f7",
    ),
    4: (
        "https://www.mass.gov/doc/hne-plan-and-benefit-template-2-for-2027/download",
        "2a32ca3f062665e0011ad1d935cd1569739a0b6d0e29d0f289e44098bee638fc",
    ),
    5: (
        "https://www.mass.gov/doc/mgbhp-plan-and-benefit-template-1-for-2027/download",
        "b29a3d6786212b3b0987cf8081099e4f0041a0d10f42b138ea25b9ed3bf7f0c8",
    ),
    6: (
        "https://www.mass.gov/doc/thpp-plan-and-benefit-template-1-for-2027/download",
        "12765a44056f15104c25fc90fc95303d7652c2aa2ff420f57af3cd11e2f3f0b2",
    ),
}


def build(cache):
    catalog = products(
        reviewed(
            cache,
            "plans.pdf",
            PRODUCTS,
            "2ae142c8459151464c363d476b673ea6cc28faa644688dfad0b9d872b9e75eb3",
        )
    )
    plans, examples = schedules(
        reviewed(
            cache,
            "guide.pdf",
            GUIDE,
            "1b1a8aaa70490ff1ec4531f1ecd4e06c5fa050b5e2898fb0f56fbdbf37c8a79a",
        )
    )
    index = json.loads((SITE / "data/MA.json").read_bytes())
    counties = {}
    for fips, (name, *_) in index.items():
        county = name.removesuffix(" County")
        # DOI page 5 and Health Connector 2027 carrier service area changes.
        counties[fips] = {
            "fallon": county in {"Middlesex", "Worcester", "Hampden"},
            "tufts": county != "Berkshire",
        }
    save(
        SITE / "standards/MA2027.json",
        {
            "counties": counties,
            "catalog": catalog,
            "individual": individual(cache, catalog),
            "products": PRODUCTS,
            "plans": plans,
            "examples": examples,
            "familySource": GUIDE + "#page=4",
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))

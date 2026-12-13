"""Verify Blue Cross NC retail tiers against the 2027 in-network SBC column."""

import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .national import SITE, save
else:
    from national import SITE, save

# Base summary name, medical deductible, separate drug deductible, tiers.
# An integer is a copay. A trailing + means after the applicable deductible.
DESIGNS = {
    "Bronze_8700": (8700, None, ["0%+"] * 5),
    "Bronze_Basic": (7000, None, [25] + ["50%+"] * 4),
    "Bronze_Complete": (4000, 1000, [20, "25+", "75+", "150+", "50%+"]),
    "Bronze_Standard": (7500, None, [25, "50+", "100+", "500+"]),
    "Silver_Choice": (3500, 200, [15, "25+", "35+", "70+", "50%+"]),
    "Silver_Preferred": (2700, None, [15] + ["50%+"] * 4),
    "Silver_Standard": (6400, None, [20, 40, "80+", "350+"]),
    "Gold_All_Copay": (0, 0, [10, 30, 60, 120, 220]),
    "Gold_Premier": (1800, 400, [10, "20+", "35+", "60+", "50%+"]),
    "Gold_Standard": (2500, None, [15, 30, 60, 250]),
}


REDUCTIONS = {
    ("Silver_Choice", "04"): (2700, 200, [15, "25+", "30+", "70+", "50%+"]),
    ("Silver_Choice", "05"): (550, 150, [10, "15+", "20+", "70+", "50%+"]),
    ("Silver_Choice", "06"): (0, 0, [5, 15, 20, 70, "50%"]),
    ("Silver_Preferred", "04"): (2000, None, [15] + ["50%+"] * 4),
    ("Silver_Preferred", "05"): (325, None, [5] + ["50%+"] * 4),
    ("Silver_Preferred", "06"): (0, None, ["No Charge"] + ["50%"] * 4),
    ("Silver_Standard", "04"): (2900, None, [20, 40, "80+", "350+"]),
    ("Silver_Standard", "05"): (800, None, [10, 20, "60+", "250+"]),
    ("Silver_Standard", "06"): (0, None, ["No Charge", 15, 50, 150]),
}


def charge(value):
    if value == "No Charge":
        return value
    if isinstance(value, str) and value.endswith("%"):
        return value + " Coinsurance"
    if isinstance(value, int):
        return f"${value}"
    if value.endswith("%+"):
        return value[:-1] + " Coinsurance after deductible"
    return "$" + value[:-1] + " Copay after deductible"


def verify(path, suffix):
    (design,) = [d for d in DESIGNS if d in path.name]
    reduction = {"04": "CSR73", "05": "CSR87", "06": "CSR94"}.get(suffix)
    if reduction and reduction not in path.name or not reduction and "CSR" in path.name:
        raise ValueError(path)
    medical, drug, tiers = (
        DESIGNS[design] if suffix == "01" else REDUCTIONS[design, suffix]
    )

    def extract(*args):
        return " ".join(
            subprocess.check_output(
                ["pdftotext", "-layout", *args, path, "-"], text=True
            ).split()
        )

    pages = extract("-l", "3")
    if "01/01/2027 - 12/31/2027" not in pages or re.findall(
        r"Tier (\d) Drugs", pages
    ) != [str(i + 1) for i in range(len(tiers))]:
        raise ValueError(path)
    if f"In-Network: ${medical:,} Individual/" not in pages:
        raise ValueError(path)
    if drug and f"${drug:,} for prescription drug" not in pages:
        raise ValueError(path)
    # Crop the Network Provider column on pages 2–3. Drop the footer and
    # repeated heading when a tier schedule continues across the page break.
    column = extract(
        "-f", "2", "-l", "3", "-x", "291", "-y", "0", "-W", "128", "-H", "612"
    )
    column = re.sub(
        r" s and exceptions, see the plan or What You Network Provider \(You will pay the least\) ",
        " ",
        column,
    )
    column = column.replace("; deductible does not apply.", "").replace(
        "prescription drug deductible", "deductible"
    )
    expected = " ".join(
        charge(t).lower() + (" copayment" if isinstance(t, int) else "") for t in tiers
    ).replace("copay after", "copayment after")
    if not re.search(
        r"(?<![\d$])" + re.escape(expected) + r"(?! after)", column.lower()
    ):
        raise ValueError((path.name, expected, column[:550]))
    return medical, drug, [charge(t) for t in tiers]


def build(cache):
    schedules = {}
    verified = {}
    for path in sorted((SITE / "data/NC").glob("*.json")):
        for p in json.loads(path.read_text())["plans"]:
            if not p["id"].startswith("11512NC"):
                continue
            for suffix, target in {"01": p, **p.get("variants", {})}.items():
                url = (
                    p["links"]["Summary of benefits"]
                    if suffix == "01"
                    else target["summary"]
                )
                if (url, suffix) not in verified:
                    verified[url, suffix] = verify(cache / url.split("/")[-1], suffix)
                medical, drug, charges = verified[url, suffix]
                directory = "Q" if len(charges) == 5 else "QS"
                if (
                    target["ded"][0] != medical
                    or (drug is not None and target["ded"][1] not in (drug, None))
                    or p["links"]["Drug list"]
                    != "https://welcome.benefitrx.com/bcbsnc-comm-formulary"
                    + ("5" if directory == "Q" else "6")
                    + "/prescription-drug-list"
                ):
                    raise ValueError(p["id"])
                record = {
                    "url": url,
                    "charges": charges,
                    "nc": directory,
                    "suffix": suffix,
                    "drugDed": drug,
                }
                if schedules.setdefault(p["id"] + "-" + suffix, record) != record:
                    raise ValueError(p["id"])
    if len(schedules) != 319 or len(verified) != 119:
        raise ValueError("Review Blue Cross NC plan availability")
    save(SITE / "rx/retail/NC2027.json", schedules)


if __name__ == "__main__":
    build(Path(sys.argv[1]))

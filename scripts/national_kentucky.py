"""Ambetter Kentucky 2027 individual exchange benefits and plan-matched medicines."""

import csv
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_rx import extract, filename
    from .national_sbc import fetch
else:
    from national import SITE, save
    from national_rx import extract, filename
    from national_sbc import fetch

GRID = "https://www.ambetterhealth.com/content/dam/centene/Centene%20Corporate/web-files/Grid/2027-AMB-Grid-Brochure-V3.csv"
SOURCE = "https://www.ambetterhealth.com/en/ky/2027-brochures/"
AREA = "https://www.ambetterhealth.com/en/ky/health-plans/coverage-map/"
DRUGS = "https://api.centene.com/ambetter/reference/drugs-AMB-KY.json"
VARIANTS = {"01": "Base", "04": "Silver 73", "05": "Silver 87", "06": "Silver 94"}
HASHES = json.loads(
    Path(__file__).with_name("national_kentucky_sources.json").read_bytes()
)

# Reviewed in-network column on pages 2–5. Distinguish office labs from
# other locations and separate hospital, ASC and professional charges.
SERVICES = {
    0: "Primary care",
    1: "Specialist",
    2: "Eligible preventive care",
    3: "Lab tests",
    4: "X-rays",
    5: "Lab tests at other locations",
    6: "Imaging",
    7: "Preferred generic drugs",
    8: "Generic drugs",
    9: "Preferred brand drugs",
    10: "Non-preferred brand or generic drugs",
    11: "Specialty drugs",
    12: "Ambulatory surgery center",
    13: "Outpatient surgery physician",
    14: "Emergency room",
    15: "Emergency ambulance",
    16: "Urgent care",
    17: "Inpatient hospital stay",
    18: "Inpatient physician and surgery fees",
    19: "Outpatient mental health",
    20: "Other outpatient mental health",
    21: "Inpatient mental health",
    23: "Delivery physician",
    24: "Delivery facility",
    25: "Home health",
    26: "Physical therapy",
    28: "Outpatient habilitation",
    30: "Skilled nursing",
    31: "Medical equipment",
}


def charges(column, deductible):
    amounts = re.split(r"(\$[\d,]+|\d+%|No charge)", column)
    rows = list(zip(amounts[1::2], amounts[2::2], strict=True))
    if (
        len(rows) != 35
        or rows[2][0] != "No charge"
        or "Tier 1a" not in rows[6][1]
        or "Office Visit" not in rows[18][1]
    ):
        raise ValueError("Review changed Ambetter network column")
    result = {}
    for i, service in SERVICES.items():
        value, detail = rows[i]
        if value == "No charge":
            value = "No Charge"
        if deductible and "deductible does not apply" not in detail:
            value += " after deductible"
        result[service] = value
    if result["Eligible preventive care"] != "No Charge":
        raise ValueError("Review preventive benefits")
    result["Virtual 24/7 primary care"] = "No Charge"
    return result


def read(cache, pid, title):
    url = f"https://api.centene.com/SBC/2027/{pid}.pdf"
    path = fetch(cache / (pid + ".pdf"), url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[pid]:
        raise ValueError("Review updated Kentucky benefits " + url)
    first = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "1", "-l", "1", path, "-"], text=True
    )
    raw = " ".join(first.split())
    variant = VARIANTS[pid[-2:]]
    label = (
        "On Exchange Plan"
        if variant == "Base"
        else variant[-2:] + "% AV Level Silver Plan"
    )
    if not all(s in raw for s in (pid, "01/01/2027", "12/31/2027", label, title + ":")):
        raise ValueError(pid)
    # Marketing names can include "$0 Rx Options".
    ded, family, limit, total = [
        int(v.replace(",", ""))
        for v in re.findall(r"\$([\d,]+)", raw.split("Important Questions")[-1])
    ]
    if family != 2 * ded or total != 2 * limit or not 0 <= ded <= limit:
        raise ValueError(pid)
    text = subprocess.check_output(
        [
            "pdftotext",
            "-layout",
            "-f",
            "2",
            "-l",
            "5",
            "-x",
            "269",
            "-W",
            "132",
            "-H",
            "600",
            path,
            "-",
        ],
        text=True,
    )
    column = " ".join(" ".join(p.split("least)")[-1].split()) for p in text.split("\f"))
    return {
        "id": pid,
        "name": title,
        "variant": variant,
        "source": url,
        "drugList": "KY",
        "dental": pid.startswith("72001KY003"),
        "ded": [ded],
        "max": [limit],
        "family": {"ded": [[ded, family]], "max": [[limit, total]]},
        "benefits": charges(column, ded),
    }


def retail(path, plans):
    ids = {p["id"][:-3]: 2027 for p in plans}
    lists = extract(path, ids)
    if lists.keys() != ids.keys() or len({frozenset(v) for v in lists.values()}) != 1:
        raise ValueError("Review changed Kentucky plan-specific drug lists")
    products = next(iter(lists.values()))
    if len(products) < 3500:
        raise ValueError("Incomplete Kentucky formulary")
    rows = sorted(
        [label, rxnorm, tier, flags] for label, tier, flags, rxnorm in products
    )
    if len({(label, code) for label, code, *_ in rows}) != len(rows):
        raise ValueError("Review conflicting Kentucky drug tiers")
    return {"rows": rows, "urls": {"KY": DRUGS}}


def build(cache, mr):
    # Validate the exchange participation list independently of the plan grid.
    counties = json.loads((SITE / "data/KY.json").read_bytes())
    coverage = json.loads((SITE / "premiums/KY2027.json").read_bytes())["counties"]
    names_by_code = {
        code: info[0].removesuffix(" County").casefold()
        for code, info in counties.items()
    }
    expected = {
        names_by_code[code]
        for code, info in coverage.items()
        if any(c["name"].startswith("Ambetter") for c in info["carriers"])
    }
    html = fetch(cache / "counties.html", AREA).read_text()
    listed = {
        s.strip().casefold()
        for s in re.findall(r"<li>([^<]+)(?:<br\s*/?>\s*)?</li>", html)
    }
    if expected != listed.intersection(names_by_code.values()) or len(expected) != 108:
        raise ValueError("Review Kentucky exchange and Ambetter service areas")
    grid = fetch(cache / "grid.csv", GRID)
    names = {}
    for row in csv.DictReader(grid.read_text(encoding="utf-8-sig").splitlines()):
        pid = row["HiosID"]
        if row["State"] == "KY" and pid[-2:] in VARIANTS:
            names[pid] = row["PlanMktgName1"].strip() + (
                " + Vision + Adult Dental" if pid.startswith("72001KY003") else ""
            )
    if names.keys() != HASHES.keys():
        raise ValueError("Review changed Kentucky plan roster")
    with ThreadPoolExecutor(4) as pool:
        plans = list(pool.map(lambda pid: read(cache, pid, names[pid]), sorted(names)))
    drugs = retail(filename(mr, DRUGS), plans)
    save(SITE / "standards/KY2027.json", {"plans": plans, "familySource": SOURCE})
    save(SITE / "standards/KY2027-retail.json", drugs)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))

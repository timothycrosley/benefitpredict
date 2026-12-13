"""Join Covered California's 2027 plan, region and ZIP tables to standard designs."""

import argparse
import hashlib
import json
import re
import urllib.request
from collections import defaultdict
from pathlib import Path

if __package__:
    from .national import quality_ratings
    from .national_workbook import workbook
else:
    from national import quality_ratings
    from national_workbook import workbook

US = Path(__file__).resolve().parents[1] / "site/us"
BASE = "https://hbex.coveredca.com/financial-reports/"
RATES = BASE + "2027%20QHP%20Rates%20-%20Bronze%20update%2011.18.26.xlsx"
ZIPS = BASE + "2027%20Plans%20by%20Zip%20-%20Individual.xlsx"
BENEFITS = (
    BASE
    + "PY%202027%20Standard%20Benefit%20Plan%20Designs%20-%20Final%20Approved%201.pdf"
)
COLUMNS = {
    "Anthem EPO": "G",
    "Anthem HMO": "H",
    "Blue Shield HMO": "I",
    "Blue Shield PPO": "J",
    "CalOptima": "K",
    "CCHP": "L",
    "Health Net HMO": "M",
    "Health Net PPO": "N",
    "IEHP": "O",
    "Kaiser": "P",
    "L.A. Care": "Q",
    "Molina": "R",
    "Sharp Premier": "S",
    "Sharp Performance": "T",
    "Valley": "U",
    "Western": "V",
}
# Individual pages of the final June 18 benefit design. The California enhanced
# CSR alternatives on later pages are not offered for the 2027 coverage year.
# Page, deductible(s), annual limit, primary, specialist, lab, x-ray, imaging,
# emergency facility (unless admitted), drug tiers 1, 2 and 3.
DESIGNS = {
    "Platinum": (2, [0], 5500, 20, 45, 25, 35, ("15%", 90), 225, 10, 25, 45),
    "Gold": (4, [0], 9600, 40, 80, 40, 85, ("25%", 125), 350, 19, 60, 90),
    "Silver": (6, [4700, 50], 11650, 50, 100, 50, 95, 325, 400, 20, 65, 95),
    "04": (10, [4700, 50], 9600, 50, 100, 50, 95, 325, 400, 20, 55, 95),
    "05": (9, [1100, 50], 4000, 15, 30, 35, 50, 100, 200, 10, 30, 50),
    "06": (9, [200, 0], 3000, 5, 8, 10, 10, 50, 50, 3, 10, 15),
    "Bronze": (
        11,
        [5800, 450],
        11650,
        60,
        100,
        50,
        "40% after deductible",
        "40% after deductible",
        "40% after deductible",
        20,
        None,
        None,
    ),
    "HDHP": (11, [7800], 7800, None, None, None, None, None, None, None, None, None),
    "Catastrophic": (
        12,
        [12000],
        12000,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
    ),
}


# Individual designs, pp. 2, 4, 6 and 9–12. The deductible column has
# an X for Silver inpatient facility charges but not outpatient surgery.
# ASC facility, physician, transportation, rehab, equipment, home health.
ADDITIONAL = {
    "Platinum": ("10%", "10%", 150, 20, "10%", "10%"),
    "Gold": ("30%", "30%", 250, 40, "20%", "20%"),
    "Silver": ("30%", "30%", 250, 50, "20%", 45),
    "04": ("30%", "30%", 250, 50, "20%", 40),
    "05": ("20%", "20%", 75, 15, "15%", 15),
    "06": ("10%", "10%", 30, 5, "10%", 3),
    "Bronze": ("40% after deductible",) * 3 + (60,) + ("40% after deductible",) * 2,
    "HDHP": (None,) * 6,
    "Catastrophic": (None,) * 6,
}
COPAY = {
    "Platinum": (100, 50, 150, 20, "10%", 20),
    "Gold": (150, 75, 250, 40, "20%", 30),
}


def design(metal, kind):
    (
        page,
        ded,
        limit,
        primary,
        specialist,
        lab,
        xray,
        imaging,
        er,
        generic,
        preferred,
        other,
    ) = DESIGNS[metal]
    if isinstance(imaging, tuple):
        imaging = imaging[kind == "Copay"]

    def rule(value):
        if value is None:
            return "No Charge after deductible"
        return f"${value}" if isinstance(value, int) else value

    facility, surgeon, ambulance, rehab, equipment, home = (
        COPAY[metal] if kind == "Copay" and metal in COPAY else ADDITIONAL[metal]
    )
    b = {
        k: rule(v)
        for k, v in {
            "Primary care": primary,
            "Urgent care": primary,
            "Outpatient mental health": primary,
            "Specialist": specialist,
            "Lab tests": lab,
            "X-rays": xray,
            "Imaging": imaging,
            "Emergency room": er,
            "Emergency ambulance": ambulance,
            "Outpatient facility fee": facility,
            "Outpatient surgery professional fee": surgeon,
            "Rehabilitative PT and OT": rehab,
            "Medical equipment": equipment,
            "Home health care": home,
            "Tier 1 drugs": generic,
            "Tier 2 drugs": preferred,
            "Tier 3 drugs": other,
        }.items()
    }
    if len(ded) == 2 and ded[1]:
        for k in ("Tier 2 drugs", "Tier 3 drugs"):
            b[k] = (
                "40% up to $500 after deductible"
                if metal == "Bronze"
                else b[k] + " after deductible"
            )
    specialty = {
        "Platinum": "10% up to $250",
        "Gold": "20% up to $250",
        "Silver": "20% up to $250",
        "04": "20% up to $250",
        "05": "15% up to $150",
        "06": "10% up to $150",
        "Bronze": "40% up to $500",
    }
    b["Tier 4 drugs"] = specialty.get(metal, "No Charge after deductible")
    if len(ded) == 2 and ded[1]:
        b["Tier 4 drugs"] += " after deductible"
    return {
        "ded": ded,
        "max": [limit],
        # Individual-market designs, pp. 2–12 and notes 4–5. Each listed
        # group threshold in these designs is twice the member threshold.
        "family": {"ded": [[d, 2 * d] for d in ded], "max": [[limit, 2 * limit]]},
        "benefits": b,
        "summary": BENEFITS + f"#page={page}",
    }


def build(folder, out):
    ratings = quality_ratings(folder.parent, (2027,))
    rates = iter(workbook(folder / "rates.xlsx", expected="Coverage Year = 2027"))
    for _ in range(6):
        headers = next(rates)
    assert headers["A"] == "Plan ID*" and headers["J"] == "Full Plan Name"
    groups = defaultdict(dict)
    info = {}
    for r in rates:
        if not r.get("A"):
            continue
        pid = r["A"]
        assert re.fullmatch(r"\d{5}CA\d{7}", pid) and pid.startswith(r["F"])
        area = r["B"].split()[-1]
        age = {"0-14": "14", "64 and over": "64"}.get(r["C"], r["C"])
        carrier = r["E"]
        if carrier == "Sharp":
            carrier += " Premier" if "Premier" in r["J"] else " Performance"
        group = groups[area, COLUMNS[carrier]]
        table = group.setdefault(pid, {})
        assert age not in table
        table[age] = round(float(r["D"]) * 100)
        fields = tuple(r[k] for k in "EGHIJ")
        assert info.setdefault(pid, fields) == fields
    assert len(info) == 213 and sum(map(len, groups.values())) == 564
    indexes = json.loads((US / "data/CA.json").read_bytes())
    areas = defaultdict(dict)
    bycounty = defaultdict(dict)
    records = iter(workbook(folder / "zip.xlsx", expected="2027 Products by Zip Code"))
    for _ in range(4):
        header = next(records)
    assert header["D"] == "FIPS County Code" and header["V"].startswith("Western")
    for r in records:
        if not r.get("E"):
            continue
        county, area, z = "06" + r["D"], r["B"], r["E"]
        assert (
            county in indexes and re.fullmatch(r"\d{5}", z) and z not in areas[county]
        )
        areas[county][z] = area
        for col in COLUMNS.values():
            if not r.get(col):
                continue
            group = groups[area, col]
            # Western reports 10 statewide, with 5 different IDs in each of areas 2 and 3.
            assert len(group) == int(r[col]) or (
                col == "V" and area in ("2", "3") and r[col] == "10" and len(group) == 5
            )
            for pid, table in group.items():
                if pid not in bycounty[county]:
                    issuer, metal, network, kind, name = info[pid]
                    benefit = design(metal, kind)
                    link = benefit.pop("summary")
                    plan = {
                        "id": pid,
                        "name": name,
                        "issuer": issuer,
                        "type": network,
                        "rating": ratings.get((2027, "CA", pid[:5], network)),
                        "metal": "Bronze" if metal == "HDHP" else metal,
                        "network": kind + " design",
                        "hsa": metal in ("HDHP", "Bronze", "Catastrophic"),
                        "referral": "Check with insurer",
                        "rates": {},
                        "zips": [],
                        "examples": [None] * 3,
                        "ehb": 1,
                        "links": {
                            "Standard benefits": link,
                            "State rates and ZIP availability": "https://hbex.coveredca.com/data-research/",
                        },
                        "design": metal,
                        **benefit,
                    }
                    if metal == "Silver":
                        plan["variants"] = {
                            k: design(k, kind) for k in ("04", "05", "06")
                        }
                    bycounty[county][pid] = plan
                plan = bycounty[county][pid]
                plan["rates"][area] = [table[str(a)] for a in range(14, 65)]
                plan["zips"].append(z)
    assert set(bycounty) == set(indexes)
    assert sum(map(len, areas.values())) == 2693
    out.mkdir(parents=True, exist_ok=True)
    for county, plans in bycounty.items():
        data = {"year": 2027, "areas": areas[county], "plans": list(plans.values())}
        (out / (county + ".json")).write_text(
            json.dumps(data, separators=(",", ":")) + "\n"
        )
    print(
        len(info),
        "California plans",
        sum(map(len, bycounty.values())),
        "county listings",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    folder = parser.parse_args().cache / "ca"
    folder.mkdir(parents=True, exist_ok=True)
    for file, url in (
        ("rates.xlsx", RATES),
        ("zip.xlsx", ZIPS),
        ("designs.pdf", BENEFITS),
    ):
        path = folder / file
        if not path.exists():
            with urllib.request.urlopen(url, timeout=120) as response:
                path.write_bytes(response.read())
    if (
        hashlib.sha256((folder / "designs.pdf").read_bytes()).hexdigest()
        != "f71c5e0830f89117e15d4de33ec28cea9c2800a662a759c4c701c4763545f1c3"
    ):
        raise ValueError("Review the updated Covered California benefit designs")
    build(folder, US / "data/CA27")

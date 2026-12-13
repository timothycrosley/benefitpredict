"""Vermont 2027 individual exchange charts. No age curve or off-exchange Silver rates."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

if __package__:
    from .national import SITE, save
    from .national_sbc import examples, fetch
else:
    from national import SITE, save
    from national_sbc import examples, fetch

BLUE = "https://www.bluecrossvt.org/documents/2027-individual-and-family-plans-chart"
MVP = "https://www.mvphealthcare.com/-/media/project/mvp/healthcare/documents/placemats/2027/vt/individual/2027-vt-individual-product-placemat.pdf"
VHC = "https://info.healthconnect.vermont.gov/"
CHART = VHC + "sites/vhc/files/documents/2027-PCB-"
SBC = (
    VHC
    + "compare-plans/qualified-health-plans/summaries-benefits-and-coverage/2027-sbcs"
)
# Reviewed against VHC Silver, Silver87 and Silver94 page 2. The MVP carrier
# placemat lists only direct-purchase Reflective Silver in these four columns.
SILVER = {
    2: (131333, 262666, 253473, 369046),
    3: (137637, 275274, 265639, 386760),
    8: (129913, 259826, 250732, 365056),
    9: (132641, 265282, 255997, 372721),
}
BLUE_NAMES = [
    "Vermont Preferred Gold",
    "Vermont Preferred Silver",
    "Vermont Preferred Bronze",
    "Vermont Select Gold CDHP",
    "Vermont Select Silver CDHP",
    "Vermont Select Bronze CDHP",
    "Platinum",
    "Gold",
    "Silver",
    "Bronze",
    "Bronze Integrated",
    "Silver CDHP",
    "Bronze CDHP",
]
MVP_NAMES = [
    "Plus Gold 3 HDHP",
    "Plus Gold 4",
    "Plus Silver 1",
    "Plus Silver 2 HDHP",
    "Plus Bronze 1",
    "Plus Bronze 5",
    "Platinum 1",
    "Gold 1",
    "Silver 3",
    "Silver 4 HDHP",
    "Bronze 2",
    "Bronze 3 HDHP",
    "Bronze 4",
]


def premiums(cache):
    tables = []
    for name, url, digest in (
        (
            "vt0",
            BLUE,
            "95a0008d5b0ea0cbcdf0068e9c1c54c7a2ff25a1b59546818bd3b2f64a0eb228",
        ),
        (
            "vt1",
            MVP,
            "0536cdfd71ecca423c2edc935578a5c309d8c61ec8534fb35804fc810130891f",
        ),
    ):
        path = cache / (name + ".pdf")
        if not path.exists():
            subprocess.run(
                ["curl", "-fsSL", "--retry", "2", "--max-time", "90", url, "-o", path],
                check=True,
            )
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(
                f"Review changed Vermont chart and VHC Silver prices before publishing {name}"
            )
        text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
        rows = [
            [
                int(x.replace(",", "").replace(".", ""))
                for x in re.findall(r"\$([\d,]+\.\d\d)", line)
            ]
            for line in text.splitlines()
        ]
        rows = [row for row in rows if row]
        if name == "vt0":
            assert len(rows) == 17 and all(len(r) == 4 for r in rows)
            # Ignore the four lower, direct-only Silver rates.
            rows = [row for i, row in enumerate(rows) if i not in (1, 5, 10, 14)]
            assert [rows[i][0] for i in (1, 4, 8, 11)] == [
                151855,
                149307,
                153833,
                159645,
            ]
        else:
            assert len(rows) == 4 and all(len(r) == 13 for r in rows)
            rows = list(zip(*rows, strict=True))
            for i, rates in SILVER.items():
                assert rows[i][0] < rates[0]
                rows[i] = rates
        for single, couple, parent, family in rows:
            assert (
                couple == 2 * single
                and abs(parent - single * 1.93) < 1
                and abs(family - single * 2.81) < 1
            )
            tables.append([single, couple, *[parent] * 3, *[family] * 3])
    return tables


# Medical deductible, medical limit, Rx deductible (None = shared), Rx limit,
# primary, specialist, urgent, ER, generic, introductory primary visits.
# Plain dollar copays bypass the deductible. A leading d means after deductible.
# A negative Rx maximum is a sublimit inside the overall maximum.
PLAT = (700, 2650, 0, 1750, 15, 30, 40, "d100", 10, 3)
GOLD = (1700, 6000, 400, 1750, 20, 55, 65, "d150", 15, 3)
BRONZE = (6450, 11100, 1100, -1750, "d35", "d90", "d100", "d50%", 15, 0)
INTEGRATED = (12000, 12000, None, 0, 40, 100, "d0", "d0", 25, 3)
CDHP = (6300, 7800, None, -1750, "d50%", "d50%", "d50%", "d50%", "d12", 0)


def full(ded, rx=-1750):
    return (ded, ded, None, rx, "d0", "d0", "d0", "d0", "d0", 0)


# Columns in the VHC Silver comparison charts, shared by both insurers for
# the two standard designs. Each carrier has two additional unique designs.
BASE = [
    (3500, 11300, 550, -1750, 40, 90, 100, "d250", 15, 3),
    (2500, 7500, None, -1750, "d10%", "d35%", "d35%", "d35%", "d10", 0),
    (3750, 9850, None, -1750, "d30", "d50", 70, "d450", "d5", 4),
    full(6500),
    (2800, 9000, 1150, 1750, "d30", "d60", 60, "d400", "d5", 3),
    full(6300),
]
ENHANCED = {
    "05": [
        (1350, 2950, 250, -550, 10, 30, 40, "d125", 10, 3),
        full(1850),
        (250, 3300, None, -1750, "d30", "d50", 50, "d250", "d5", 4),
        full(1850),
        (450, 3000, 450, 1000, "d5", "d30", 30, "d100", "d5", 3),
        full(2000),
    ],
    "06": [
        (500, 2100, 0, -350, 5, 15, 25, "d75", 5, 3),
        full(1150, -1150),
        (0, 1750, None, -1750, 15, 35, 35, 250, 5, 4),
        full(1050, -1050),
        (0, 2400, 0, 1000, 5, 10, 10, 100, 5, 0),
        full(1050, -1050),
    ],
}
BLUE_DESIGNS = [
    (1550, 5650, None, -1750, "d20", "d40", 60, "d250", "d5", 4),
    BASE[2],
    (10900, 10900, None, 0, "d0", "d0", "d0", "d0", "d0", 4),
    full(3700),
    BASE[3],
    full(9000, 0),
    PLAT,
    GOLD,
    BASE[0],
    BRONZE,
    INTEGRATED,
    BASE[1],
    CDHP,
]
MVP_DESIGNS = [
    full(3300),
    (5000, 8000, 250, 500, 0, 0, 0, "d500", 0, 0),
    BASE[4],
    BASE[5],
    (7250, 10000, 900, 0, "d40", "d100", 100, "d50%", 15, 3),
    (9950, 9950, None, 0, "d0", "d0", "d0", "d0", 10, 5),
    PLAT,
    GOLD,
    BASE[0],
    BASE[1],
    BRONZE,
    CDHP,
    INTEGRATED,
]


def rule(value):
    token = str(value)
    cost = token.removeprefix("d")
    return ("No Charge" if cost == "0" else cost if "%" in cost else "$" + cost) + (
        " after deductible" if token.startswith("d") else ""
    )


def benefits(row, aggregate):
    d, m, rd, rm, primary, special, urgent, er, generic, free = row
    ded = [d] if rd is None else [d, rd]
    limits = [m, rm] if rm > 0 else [m]
    result = {
        "ded": ded,
        "max": limits,
        "family": {
            "ded": [[x * 2 if aggregate else x, x * 2] for x in ded],
            "max": [[min(12000, x * 2) if aggregate else x, x * 2] for x in limits],
        },
        "benefits": {
            "Eligible preventive care": "No Charge",
            "Primary care": rule(primary),
            "Specialist": rule(special),
            "Urgent care": rule(urgent),
            "Emergency room": rule(er),
            "Generic drugs": rule(generic),
        },
        "rxSublimit": max(0, -rm),
        "freeVisits": {"Primary care": free} if free else None,
        "hsa": aggregate and free == 0,
    }
    return result


# In-network imaging, as distinct from some office lab fees and hospital visits.
IMAGING = [
    "d750",
    "d1750",
    "d0",
    "d0",
    "d0",
    "d0",
    "d10%",
    "d35%",
    "d50%",
    "d50%",
    "d0",
    "d35%",
    "d50%",
    "d0",
    "d500",
    "d1400",
    "d0",
    "d50%",
    "d0",
    "d10%",
    "d35%",
    "d50%",
    "d35%",
    "d50%",
    "d50%",
    "d0",
]


def enrich(cache, doc, plan, i):
    url, digest = doc
    path = fetch(cache / url.split("/")[-1], url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review changed SBC: " + url)
    text = " ".join(
        subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True).split()
    )
    blue = i < 13
    assert "01-01-2027" in text and "without a referral" in text
    assert plan["name"] in text[:200], text[:100]
    kind = "EPO" if blue else "HMO"
    assert "Plan Type: " + kind in text
    assert all(
        f"${amount:,}" in text[:4500] for amount in (plan["ded"][0], plan["max"][0])
    )
    plan.update(type=kind, referral="No", examples=examples(text))
    plan["links"]["Summary of benefits"] = url
    services = plan["benefits"]
    services["Imaging"] = rule(IMAGING[i])
    if blue:
        if i == 0:
            plan["family"]["max"][0][0] = 5650
        # Preferred plans have special routine lab rules under the office visit allowance.
        if i >= 3:
            services["Lab tests"] = services["X-rays"] = services["Imaging"]
    else:
        services["Tier 1 drugs"] = services.pop("Generic drugs")
        plan["hsa"] = plan["hsa"] or i == 16
    services["Outpatient mental health"] = services["Primary care"]
    if plan["freeVisits"]:
        plan["freeVisits"]["Outpatient mental health"] = plan["freeVisits"][
            "Primary care"
        ]
        plan["sharedVisits"] = True
    for variant in plan.get("variants", {}).values():
        variant["examples"] = [None] * 3
        if not blue:
            variant["benefits"]["Tier 1 drugs"] = variant["benefits"].pop(
                "Generic drugs"
            )
        variant["benefits"]["Outpatient mental health"] = variant["benefits"][
            "Primary care"
        ]
        if variant["freeVisits"]:
            variant["freeVisits"]["Outpatient mental health"] = variant["freeVisits"][
                "Primary care"
            ]


def build(cache):
    cache.mkdir(exist_ok=True, parents=True)
    rates = premiums(cache)
    plans = []
    docs = json.loads(
        Path(__file__).with_name("national_vermont_sbc.json").read_bytes()
    )
    for i, (name, row, band) in enumerate(
        zip(BLUE_NAMES + MVP_NAMES, BLUE_DESIGNS + MVP_DESIGNS, rates, strict=True)
    ):
        blue = i < 13
        metal = next(m for m in ["Platinum", "Gold", "Silver", "Bronze"] if m in name)
        aggregate = (i < 6 or "HDHP" in name or "CDHP" in name) and i != 16
        obj = benefits(row, aggregate)
        links = {
            "Plan comparison": BLUE + "#page=2" if blue else MVP,
            "Benefit summaries": SBC,
        }
        if metal != "Bronze":
            links["Marketplace rates"] = (
                CHART
                + ("Silver" if metal == "Silver" else "PlatinumGold")
                + ".pdf#page=2"
            )
        obj.update(
            id=f"VT27-{i + 1:02}",
            localId=True,
            issuer="Blue Cross and Blue Shield of Vermont"
            if blue
            else "MVP Health Care",
            name=("BCBSVT " if blue else "MVP VT ") + name,
            metal=metal,
            type="",
            network="",
            referral="Check plan",
            ehb=1,
            rates={"1": band},
            examples=[None] * 3,
            links=links,
        )
        if metal == "Bronze":
            obj["hsa"] = True
        if "Plus" in name:
            obj["includes"] = [
                "Well-being reimbursement up to $600 per contract",
                "Acupuncture allowance up to $500 per member",
            ]
        if "Preferred" in name:
            obj["familyVisitLimit"] = 12
            obj["includes"] = [
                "Extra qualifying specialist visits for heart disease or diabetes"
            ]
        if metal == "Silver":
            col = BASE.index(row)
            obj["variants"] = {}
            for suffix, designs in ENHANCED.items():
                v = benefits(designs[col], col in (1, 2, 3))
                v["summary"] = (
                    CHART
                    + "Silver"
                    + ("87" if suffix == "05" else "94")
                    + ".pdf#page=2"
                )
                v["hsa"] = False
                obj["variants"][suffix] = v
        enrich(cache, docs[obj["id"]], obj, i)
        plans.append(obj)
    return {"year": 2027, "plans": plans}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    args = ap.parse_args()
    data = build(args.cache)
    for fips in json.loads((SITE / "data/VT.json").read_bytes()):
        save(SITE / "data/VT27" / (fips + ".json"), data)

"""UPMC's 2027 Individual and Family guide, printed pages 22–27 and 32–35."""

import re
from hashlib import sha256

GUIDE = "https://flipbooks.upmc.com/2027-inf-sales-guide"
DIGEST = "2acd83f09686264e80275e7f8265b514e16cae2994f53f232ce6d7ee4a5d9b61"
CATEGORIES = (
    "Select generic (SG)",
    "Preferred generic (PG)",
    "Preferred brand or generic (PBG)",
    "Nonpreferred (NP)",
    "Specialty (SP)",
)
FORMULARY = "https://upmc.widen.net/content/24yzvmw3xw/original/January-2027-Advantage-Choice-Formulary-Book_WEB.pdf?u=qajn9w"
FREE = "No Charge"
AFTER = " after deductible"
GOLD = [FREE, "$10", "$50", "$100", "50% up to $500"]
BRONZE = [FREE, "$30", *[f"{pct}% up to $500" + AFTER for pct in (30, 50, 50)]]
SILVER = [FREE, "$20", "$60", "$120", "50% up to $500"]
VIRTUAL = GOLD[:2] + [v + AFTER for v in GOLD[2:]]
REDUCED = [FREE, FREE, "$15", "$45", "50% up to $500"]
VIRTUAL_REDUCED = [FREE, FREE, "$25", "$50", "50% up to $500"]

# Page, deductible, OOP, PCP, specialist/urgent, lab, hospital %, retail SG/PG/PBG/NP/SP.
BASE = {
    "Advantage Catastrophic $12,000/$0": (22, 12000, 12000, None, None, None, 0, None),
    "Advantage Bronze $6,700/$0": (22, 6700, 12000, None, None, None, 40, BRONZE),
    "Advantage Silver $7,000/$45": (23, 7000, 10600, 45, 65, 65, 40, SILVER),
    "Advantage Gold $1,000/$20": (23, 1000, 7500, 20, 50, 50, 30, GOLD),
    "Advantage Gold HSA $2,900/10%": (
        23,
        2900,
        6000,
        None,
        None,
        None,
        10,
        [v + AFTER for v in GOLD],
    ),
    "First Care Gold $0/$20": (24, 0, 8750, 20, 50, 50, 30, GOLD),
    "First Care Bronze $8,500/$50": (24, 8500, 12000, 50, 100, 100, 40, BRONZE),
    "VirtualCare Silver $4,400/$35": (25, 4400, 10600, 35, 50, 50, 20, VIRTUAL),
    "VirtualCare Bronze $3,300/$50": (25, 3300, 12000, 50, 80, 80, 40, BRONZE),
}
CSR = {
    "Advantage": [
        (26, 2800, 9500, 45, 65, 65, 40, SILVER),
        (27, 0, 4000, 30, 45, 45, 40, REDUCED),
        (27, 0, 2300, 0, 0, 0, 40, REDUCED),
    ],
    "VirtualCare": [
        (26, 3400, 8900, 35, 50, 50, 20, VIRTUAL),
        (
            27,
            700,
            3000,
            30,
            40,
            35,
            20,
            VIRTUAL_REDUCED[:2] + [v + AFTER for v in VIRTUAL_REDUCED[2:]],
        ),
        (27, 0, 2500, 10, 25, 10, 20, VIRTUAL_REDUCED),
    ],
}


def verify(cache):
    if sha256((cache / "upmc-guide.pdf").read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Review updated UPMC 2027 benefit tables")


def schedule(row):
    page, d, m, pcp, specialist, lab, pct, rx = row
    hospital = (f"{pct}%" if pct else FREE) + (AFTER if d else "")

    def copay(value):
        return hospital if value is None else f"${value}" if value else FREE

    b = {
        "Specialist": copay(specialist),
        "Urgent care": copay(specialist),
        "Lab tests": copay(lab),
        "Emergency room": hospital,
        "Inpatient hospital stay": hospital,
        "Outpatient hospital services": hospital,
        "Outpatient mental health": copay(pcp),
        "Preventive care": FREE,
    }
    if d == 6700:
        b["Outpatient mental health"] = FREE + AFTER
    # The guide doesn't specify terms for initial catastrophic primary care visits.
    if d != 12000:
        b["Primary care"] = b["Outpatient mental health"]
    # The sales guide uses categories, not sequential formulary tier numbers.
    if rx:
        for category, rule in zip(CATEGORIES, rx, strict=True):
            b[category + " drugs"] = rule
    out = {
        "ded": [d],
        "max": [m],
        "family": {"ded": [[2 * d if d == 2900 else d, 2 * d]], "max": [[m, 2 * m]]},
        "benefits": b,
    }
    if page == 24:
        b["Outpatient mental health"] = FREE
        b["Virtual primary care"] = "$10" if not d else "$25"
        b["Virtual specialist"] = "$25" if not d else "$50"
        out["initialCopays"] = {
            s: [1, 0]
            for s in (
                "Primary care",
                "Specialist",
                "Virtual primary care",
                "Virtual specialist",
            )
        }
        if not d:
            b["Emergency room"] = "$350"
            b["Outpatient hospital services"] = "$400"
    if page == 25:
        b["Virtual specialist"] = "$25" if d == 4400 else "$40"
    return out


def attach(p):
    name, network = p["name"].removeprefix("UPMC ").split(" - ")
    row = BASE[name]
    page, d, m, *_ = row
    match = re.fullmatch(
        r"(Partner|Select|Premium|Standard) Network(?: with Adult Dental and Visi?on)?",
        network,
    )
    if (
        not match
        or {"Partner": "EPO", "Select": "EPO", "Premium": "PPO", "Standard": "HMO"}[
            match[1]
        ]
        != p["type"]
        or p["metal"] not in name
    ):
        raise ValueError(p["id"])
    if p["id"] != "16481PA0120038":
        if (p["ded"], p["max"], p["family"]) != (
            [d],
            [m],
            {"ded": [[d, 2 * d]], "max": [[m, 2 * m]]},
        ):
            raise ValueError(p["id"])
    elif d != 12000:
        raise ValueError(p["id"])
    p["network"] = match[1] + " Network"
    p["links"]["UPMC plan guide"] = GUIDE
    p["links"]["Drug list"] = FORMULARY
    p["links"]["Plan policies"] = (
        "https://www.upmchealthplan.com/individuals/plans-and-services/health-insurance"
    )
    p.update(schedule(row))
    p["guidePage"] = page
    if p["metal"] == "Silver":
        p.pop("unverifiedCSR")
        p["variants"] = {
            suffix: {"summary": GUIDE, "guidePage": variant[0], **schedule(variant)}
            for suffix, variant in zip(
                ("04", "05", "06"), CSR[name.split()[0]], strict=True
            )
        }
    if d not in (2900, 12000):
        p["virtualCare"] = {"Urgent care": "UPMC 24/7 video visits in Pennsylvania"}
        if page == 25:
            p["virtualCare"].update(
                {
                    s: "UPMC VirtualCare in Pennsylvania"
                    for s in ("Primary care", "Outpatient mental health")
                }
            )
    else:
        p["benefits"]["UPMC 24/7 video visit in Pennsylvania"] = FREE + AFTER

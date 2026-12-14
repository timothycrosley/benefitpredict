"""2027 Idaho DOI county tables with carrier-specific benefits and age rates."""

import argparse
import hashlib
import html
import json
import re
import subprocess
from pathlib import Path

from python_calamine import CalamineWorkbook

if __package__:
    from .national import SITE, save
    from .national_oregon import CURVE
    from .national_sbc import examples, fetch
    from .national_select import attach
else:
    from national import SITE, save
    from national_oregon import CURVE
    from national_sbc import examples, fetch
    from national_select import attach

BASE = "https://apps.doi.idaho.gov/main/publicforms/RateReview?Indiv=Yes&Group=&Year=2027&PM.County={}&submit=Show"
DOCS = json.loads(Path(__file__).with_name("national_idaho_sources.json").read_bytes())
AGE = [765, 833, 859, 885, 913, 941, 970] + CURVE[7:]
LUKE = "blt403696d161a56e25"
LUKE_PLANS = {
    "Expanded Bronze": (
        "blt10af48584d19394c",
        1,
        8750,
        12000,
        "25",
        "100",
        "75",
        "50%d",
        "50%d",
        "50%d",
    ),
    "Expanded Bronze HDHP": (
        "blt7a9dab44b8dccb27",
        2,
        8000,
        8500,
        "0d",
        "50%d",
        "50%d",
        "50%d",
        "50%d",
        "50%d",
    ),
    "Silver 5800": (
        "bltce030eae979b08c8",
        3,
        5800,
        9200,
        "0",
        "60",
        "60",
        "40%d",
        "80",
        "40%d",
    ),
    "Gold": (
        "blt8b5a0dce44945587",
        4,
        2000,
        7500,
        "0",
        "30",
        "30",
        "10%d",
        "50",
        "10%d",
    ),
    "Silver 5000 Rx 1500": (
        "blt1cdd96cf8e2feec1",
        5,
        5000,
        8000,
        "25",
        "150d",
        "150d",
        "40%d",
        "200d",
        "40%d",
    ),
}

# Tables are keyed by the plan's marketing name, not an assumed deductible.
# Service order is PCP, specialist, urgent care, ER, lab, imaging. "d" means
# after deductible. Omit combined facility/professional rules we cannot price.
BLUE = {
    12000: (12000, "0d", "0d", "0d", "0d", "0d", "0d", "0d"),
    6250: (9000, "20%d", "20%d", "20%d", None, "20%d", None, "5d"),
    8000: (11000, "50", "80", "75", None, "50", None, "20"),
    3200: (10000, "20", "70", "40", None, "55", "400", "20"),
    4000: (10000, "40", "65", "70", "50%d", "50%d", "50%d", "10"),
    5500: (10000, "25", "55", "50", None, "40%d", None, "15"),
    7100: (8850, "15", "50", "70", "40%d", "40%d", "40%d", "15"),
    2000: (8000, "20", "50", "35", None, "20%d", None, "0"),
}
MODA = {
    1250: (9000, "15", "30", "15%d", "15%d", "5"),
    2200: (9000, "10", "30", "10%d", "10%d", "0"),
    3000: (10250, "25", "70", "35%d", "35%d", "15"),
    4000: (9500, "10", "50", "400d", "60", "5"),
    6400: (8500, "25", "70", "35%d", "35%d", "15"),
    9500: (11000, "50", "100", "25%d", "25%d", "40"),
    12000: (12000, "50", "125", "0d", "75", "40"),
    8700: (8700, "0d", "0d", "0d", "0d", "0d"),
}
COOP = {
    "LINK PLATINUM": (1000, 2500, "10%d", "5"),
    "LINK GOLD": (3000, 8000, "30%d", "5"),
    "LINK SILVER": (9000, 11000, "40%d", "10"),
    "LINK BRONZE": (12000, 12000, "0d", "25"),
    "ACCESS GOLD": (2000, 7000, "30%d", "5"),
    "ACCESS SILVER": (9000, 10000, "40%d", "10"),
    "ACCESS BRONZE": (10000, 12000, "50%d", "10"),
}
REGENCE = {
    "ICON Bronze 8500 POS": ("reg", 8500, "60", "120", "50%d"),
    "ICON Gold 1500 POS": ("IMI30030", 1500, "10", "70", "20%d"),
    "ICON Silver 6500 POS": ("IMI30042", 6500, "10", "60", "10%d"),
}
MOLINA = "https://www.molinahealthcare.com/-/media/project/pws/healthcare/pdf/pdf/ifp/id/materials/sbc/2027/english/ID27SBCE_G1DV_1.pdf"
SERVICES = [
    "Primary care",
    "Specialist",
    "Urgent care",
    "Emergency room",
    "Lab tests",
    "Imaging",
]


def rule(code):
    code = str(code)
    value = code.removesuffix("d")
    return ("No Charge" if value == "0" else value if "%" in value else "$" + value) + (
        " after deductible" if code.endswith("d") else ""
    )


def benefits(plan, ded, limit, *fees, rx=None, family=False):
    svc = {"Eligible preventive care": "No Charge"}
    for label, code in zip(SERVICES, fees, strict=True):
        if code is not None:
            svc[label] = rule(code)
    if "Lab tests" in svc:
        svc["X-rays"] = svc["Lab tests"]
    plan.update(benefits=svc, ded=[ded], max=[limit])
    if family:
        plan["family"] = {"ded": [[ded, 2 * ded]], "max": [[limit, 2 * limit]]}
    if rx:
        plan["ded"].append(rx)
        if family:
            plan["family"]["ded"].append([rx, 2 * rx])
    return svc


def documents(cache):
    texts = {}
    for key, (url, digest) in DOCS.items():
        blue = key.startswith("61589")
        path = fetch(
            cache
            / ("blue/" + key if blue else key + (".xls" if key == LUKE else ".pdf")),
            url,
        )
        if key != LUKE:
            text = " ".join(
                subprocess.check_output(
                    ["pdftotext", "-layout", path, "-"], text=True
                ).split()
            )
            assert "2027" in text
            texts[key] = text
        if (
            hashlib.sha256(
                texts[key].encode() if blue else path.read_bytes()
            ).hexdigest()
            != digest
        ):
            raise ValueError("Review changed Idaho source " + url)
    return texts


def luke_rates(cache):
    book = CalamineWorkbook.from_path(str(cache / (LUKE + ".xls")))
    rows = book.get_sheet_by_name("Rate Table").to_python()
    assert "2027" in rows[0][0]
    out = {}
    for pid, area, _, age, rate, *_ in rows[13:]:
        if not pid:
            continue
        band = out.setdefault((pid, area[-1]), [])
        assert age == (["0-14", *range(15, 64), "64 and over"][len(band)])
        band.append(round(rate * 100))
    for band in out.values():
        assert len(band) == 51 and all(
            abs(v - band[26] * k / 1278) < 2 for v, k in zip(band, AGE, strict=True)
        )
    return out


# In increasing order of assistance (73%, 87%, 94%). Each document
# replaces the whole service table, including prescription rules.
BLUE_SILVER = {
    3200: [
        (3200, 8400, 20, 65, 40, None, 55, 400, 20, 1200),
        (200, 3000, 0, 45, 30, None, 50, 250, 10, 400),
        (0, 2300, 0, 5, 20, None, 10, 200, 0, 100),
    ],
    4000: [
        (3300, 8500, 40, 60, 60, "50%d", "50%d", "50%d", 10, None),
        (0, 3400, 40, 60, 60, "50%", "50%", "50%", 4, None),
        (0, 2000, 10, 25, 25, "20%", "20%", "20%", 4, None),
    ],
    5500: [
        (4750, 8600, 20, 55, 50, None, "30%d", None, 15, 1100),
        (650, 3100, 20, 45, 30, None, "20%d", None, 10, 250),
        (0, 2350, 0, 5, 30, None, "20%", None, 5, 100),
    ],
    7100: [
        (3800, 8600, 15, 50, 65, "40%d", "40%d", "40%d", 15, None),
        (700, 3000, 15, 30, 55, "40%d", "40%d", "40%d", 10, None),
        (0, 2000, 5, 25, 40, "20%", "20%", "20%", 5, None),
    ],
}
LUKE_SILVER = {
    5800: [
        ("blt3c9fdfd7676df10d", 5600, 8650, 0, 60, 80, "40%d", 0),
        ("blt0374d5579e04bdc4", 1000, 3350, 0, 30, 40, "20%d", 0),
        ("bltb1b6d99cf2fecc67", 300, 1550, 0, 25, 30, "10%d", 0),
    ],
    5000: [
        ("bltcf086062a2e7e3b9", 3800, 8000, 20, 70, 60, "40%d", 1500),
        ("bltcd7f3988c1b1d700", 800, 3750, 0, 30, 20, "30%d", 200),
        ("blt6ff857b79bae2f94", 300, 2500, 0, 30, 0, "20%d", 0),
    ],
}
COOP_SILVER = {
    "ACCESS": [
        (5500, 8500, 40, 65, "30%d", 10),
        (1000, 3000, 30, 40, "30%d", 5),
        (0, 2000, 20, 25, "20%", 0),
    ],
    "LINK": [
        (8000, 9500, 0, 65, "40%d", 10),
        (750, 4000, 0, 40, "30%d", 5),
        (0, 3000, 0, 25, "20%", 0),
    ],
}


# Blue Cross in-network prescription rows, keyed by marketing deductible
# and variant. Order: nonpreferred generic, preferred and nonpreferred brand,
# preferred and nonpreferred specialty. The first generic is in BLUE above.
BLUE_RX = {
    12000: [("0d",) * 5],
    6250: [("10d", "30d", "50d", "30%d", "50%d")],
    8000: [(30, "60d", "80d", "30%d", "50%d")],
    2000: [(10, "30d", "50d", "30%d", "50%d")],
    5500: [
        (20, "30d", "50d", "30%d", "50%d"),
        (20, "30d", "50d", "30%d", "50%d"),
        (15, "30d", "50d", "30%d", "50%d"),
        (10, "30d", "50d", "30%d", "50%d"),
    ],
    3200: [
        (25, "40d", "60d", "30%d", "50%d"),
        (25, "40d", "60d", "30%d", "50%d"),
        (15, "30d", "50d", "30%d", "50%d"),
        (10, "30d", "50d", "30%d", "50%d"),
    ],
    4000: [
        (20, "20%d", "40%d", "30%d", "50%d"),
        (20, "20%d", "40%d", "30%d", "50%d"),
        (8, "20%", "40%", "30%", "50%"),
        (8, "20%", "40%", "30%", "50%"),
    ],
    7100: [
        (25, "30%d", "50%d", "40%d", "50%d"),
        (20, "30%d", "50%d", "40%d", "50%d"),
        (15, "30%d", "50%d", "40%d", "50%d"),
        (10, "30%", "50%", "40%", "50%"),
    ],
}


# These headings and line wraps belong to the digest-checked Idaho SBCs.
# In the layout text, the 60% out-of-network column starts on the same line.
BLUE_ROWS = {
    "Outpatient mental health": "If you have mental Outpatient services",
    "Rehabilitative PT and OT": "ReHabilitation Services",
    "Medical equipment": "Durable Medical Equipment",
    "Outpatient facility fee": "Facility fee (e.g., ambulatory surgery",
    "Outpatient surgery professional fee": "Physician/surgeon fees",
    "Inpatient hospital stay": "Facility fee (e.g., hospital room)",
    "Inpatient physician and surgery fees": "Physician/surgeon fee",
}


def blue_cost(row, office=False):
    first, sep, _ = row.partition(" 60% Coinsurance after")
    if not sep:
        raise ValueError("Missing Blue Cross of Idaho network column")
    if first == "No charge after Deductible":
        return rule("0d")
    if m := re.fullmatch(r"(\d+%) Coinsurance after", first):
        return rule(m[1] + "d")
    if "does not apply" in row:
        if m := re.fullmatch(r"(\d+%) Coinsurance, Deductible", first):
            return rule(m[1])
        if m := re.fullmatch(r"\$(\d+) Copay/visit, (Deductible|\d+%)", first):
            return rule(m[1])
        if office and first.startswith("No charge for office visit,"):
            return rule("0")
    raise ValueError("Review Blue Cross of Idaho cost " + first)


def blue_services(plan, text):
    limits = plan.setdefault("limits", {})
    for service, label in BLUE_ROWS.items():
        row = text.partition(label + " ")[2]
        mental = service == "Outpatient mental health"
        if mental:
            row = row.partition("Inpatient services")[0]
            note = "Office visit only. Facility and other services can cost more."
            if "pediatric outpatient psychotherapy" in row:
                note += " Pediatric outpatient psychotherapy may have no cost sharing."
            limits[service] = {"note": note}
        elif service == "Rehabilitative PT and OT":
            row = row.partition("Habilitation Services")[0]
            if "20 visit annual max." not in row:
                raise ValueError("Review Blue Cross rehabilitation limits")
            limits[service] = {"quantity": 20, "unit": "Visit(s) per Year"}
        else:
            row = row[:158]
            if "Preauthorization required." not in row:
                raise ValueError("Review Blue Cross preapproval rules")
            limits[service] = {"note": "Preapproval required"}
        plan["benefits"][service] = blue_cost(row, office=mental)


def reductions(plan, texts):
    issuer = plan["issuer"]
    base = plan["ded"][0]
    variants = {}
    for i, (suffix, percent) in enumerate(
        zip(("04", "05", "06"), (73, 87, 94), strict=True)
    ):
        v = {"hsa": False}
        if issuer.startswith("Blue Cross"):
            key = plan["id"] + "-" + suffix
            d, m, pc, sp, uc, er, lab, img, generic, rx = BLUE_SILVER[base][i]
            assert (
                key in texts[key]
                and f"In-Network ${d:,}" in texts[key]
                and f"Provider ${m:,} person/" in texts[key]
            )
            svc = benefits(v, d, m, pc, sp, uc, er, lab, img, family=True)
            if rx:
                v["ded"].append(rx)
                v["family"]["ded"].append([None, None])
            blue_services(v, texts[key])
            if base == 3200:
                svc["X-rays"] = rule([100, 50, 10][i])
            svc["Preferred generic drugs"] = rule(generic)
        elif issuer.startswith("St. Luke"):
            key, d, m, pc, sp, lab, share, rx = LUKE_SILVER[base][i]
            assert f"{percent}% Cost Share" in texts[key]
            svc = benefits(v, d, m, pc, sp, sp, share, lab, share, rx=rx, family=True)
        elif issuer.startswith("Mountain"):
            network = plan["network"]
            key = f"2027_{network}_SILVER_{percent}_SBC"
            d, m, pc, sp, share, generic = COOP_SILVER[network][i]
            svc = benefits(v, d, m, pc, sp, sp, share, share, share, family=True)
            svc["Generic drugs"] = rule(generic)
        else:
            plan["unverifiedCSR"] = True
            return
        if not issuer.startswith("Blue Cross"):
            svc["Outpatient mental health"] = rule(pc)
        v["summary"] = DOCS[key][0]
        v["examples"] = examples(texts[key])
        variants[suffix] = v
    plan["variants"] = variants


def base_plan(issuer, name, metal, texts):
    local = "ID27-" + hashlib.sha256((issuer + "|" + name).encode()).hexdigest()[:12]
    links = {}
    p = {
        "ehb": 1,
        "id": local,
        "localId": True,
        "name": name,
        "issuer": issuer,
        "metal": metal,
        "type": "",
        "network": "",
        "referral": "Check plan",
        "ded": [None],
        "max": [None],
        "examples": [None] * 3,
        "benefits": {},
        "links": links,
        "hsa": metal in ("Bronze", "Catastrophic"),
    }

    def summary(key):
        links["Summary of benefits"] = DOCS[key][0]
        p["examples"] = examples(texts[key])

    if issuer.startswith("Blue Cross"):
        ded = int(name.split()[-1])
        p["issuer"] = "Blue Cross of Idaho"
        p["network"] = name.split(metal)[0].strip()
        match = [
            key
            for key, (url, _) in DOCS.items()
            if key.startswith("61589")
            and "-" not in key
            and url.endswith("&name=" + name.replace(" ", "_"))
        ]
        if not match:
            assert name == "Hometown Southwest Gold 2000"
            return p
        (pid,) = match
        t = texts[pid]
        limit, pcp, spec, urgent, er, lab, img, rx = BLUE[ded]
        assert (
            pid + "-00_01" in t
            and f"In-Network ${ded:,} person/" in t
            and f"Provider ${limit:,} person/" in t
        )
        p.update(
            id=pid,
            localId=False,
            referral=re.search(r"Do you need a Referral to see a (Yes|No)", t)[1],
        )
        summary(pid)
        svc = benefits(p, ded, limit, pcp, spec, urgent, er, lab, img, family=True)
        blue_services(p, t)
        if ded in (2000, 3200, 5500):
            p["ded"].append({2000: 1000, 3200: 1200, 5500: 1100}[ded])
            p["family"]["ded"].append([None, None])
        svc["Preferred generic drugs"] = rule(rx)
        if ded == 8000:
            svc["X-rays"] = rule("40%d")
        if ded == 3200:
            svc["X-rays"] = rule("100")
        if ded == 12000:
            p["earlyCopay"] = 30
    elif issuer == "SelectHealth":
        p["network"] = name.removeprefix("Select Health ").split()[0]
        return p
    elif issuer.startswith("Moda"):
        links["Plan comparison"] = DOCS["moda"][0]
        p["network"] = "Moda Select Idaho"
        ded = int(re.search(r"\d+", name.replace(",", ""))[0])
        limit, pcp, spec, er, lab, video = MODA[ded]
        svc = benefits(p, ded, limit, pcp, spec, spec, er, lab, None)
        svc["Outpatient mental health"] = rule(pcp)
        svc["Virtual care"] = rule(video)
        if "Vision Exam" in name:
            p["includes"] = ["Vision exam"]
    elif issuer.startswith("St. Luke"):
        key, n, ded, limit, *fees = LUKE_PLANS[
            name.removeprefix("St Luke's Health Plan ")
        ]
        p.update(type="POS", id=f"92170ID017000{n}", localId=False, referral="No")
        summary(key)
        links["Carrier rates (XLS)"] = DOCS[LUKE][0]
        svc = benefits(p, ded, limit, *fees, rx=1500 if n == 5 else None, family=True)
        svc["Outpatient mental health"] = svc["Primary care"]
    elif issuer.startswith("Mountain"):
        key = "2027_" + name.replace(" ", "_") + "_SBC"
        summary(key)
        p.update(
            network=name.split()[0],
            type="PPO" if name.startswith("ACCESS") else "POS",
            referral="No",
        )
        links["Plan comparison"] = DOCS["coop"][0]
        if name in COOP:
            ded, limit, share, rx = COOP[name]
            pcp = "40" if name.startswith("ACCESS") else "0"
            spec = "80"
        else:
            ded = limit = 9000 if "HDHP" in name else 12000
            share = rx = pcp = spec = "0d"
            if metal == "Catastrophic":
                p["freeVisits"] = {"Primary care": 3}
        svc = benefits(p, ded, limit, pcp, spec, spec, share, share, share, family=True)
        svc["Generic drugs"] = rule(rx)
        if name.startswith("ACCESS") and name in COOP:
            svc["Outpatient mental health"] = rule("40")
            p["freeVisits"] = {"Outpatient mental health": 1}
    elif issuer.startswith("Regence"):
        p["network"] = name.split()[0].upper()
        if name in REGENCE:
            key, ded, pcp, spec, share = REGENCE[name]
            summary(key)
            p.update(type="POS", referral="No")
            svc = benefits(
                p, ded, 12000, pcp, spec, spec, share, share, share, family=True
            )
            svc["Outpatient mental health"] = rule(pcp)
    elif issuer == "Molina Healthcare":
        if name == "Molina Gold Core 1500 Plus with Adult Dental and Vision":
            links["Summary of benefits"] = MOLINA
            p.update(referral="No", examples=[4400, 2600, 1950])
            svc = benefits(
                p, 1500, 8100, "20", "55", "50", "25%d", "25", "25%d", family=True
            )
            svc["X-rays"] = rule("25%d")
    else:
        raise ValueError(issuer)
    if metal == "Silver":
        reductions(p, texts)
    if issuer.startswith("Blue Cross"):
        labels = (
            "Non-preferred generic drugs",
            "Preferred brand drugs",
            "Non-preferred brand drugs",
            "Preferred specialty drugs",
            "Non-preferred specialty drugs",
        )
        for target, codes in zip(
            [p, *p.get("variants", {}).values()], BLUE_RX[ded], strict=True
        ):
            target["benefits"].update(
                {name: rule(code) for name, code in zip(labels, codes, strict=True)}
            )
    return p


def parse(page, county):
    assert f"Rates by Metal Level - {county}" in page and "2027 Plan Name" in page
    table = page.split("tableizer-table")[-1]
    metal = None
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.DOTALL):
        cells = [
            " ".join(html.unescape(re.sub("<[^>]*>", "", s)).split())
            for s in re.findall("<td>(.*?)</td>", row, re.DOTALL)
        ]
        if not cells:
            continue
        issuer, name, dollars = cells
        if not name:
            assert issuer in ("Bronze", "Silver", "Gold", "Platinum", "Catastrophic")
            metal = issuer
            continue
        assert (
            metal
            and metal.lower() in name.lower()
            and re.fullmatch(r"\$[\d,]+\.\d{2}", dollars)
        )
        if "off exchange" in name.lower():
            continue
        yield issuer, name, metal, int(dollars.translate(str.maketrans("", "", ",$.")))


COOP_PLANS = "https://rmm.mhc.coop/plans_providers/38128_ID_Plans_2027.json"
COOP_FORMULARY = "https://cbg.adaptiverx.com/web/json?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B681AF5B773482B2817"
# Standard, 73%, 87%, 94% silver. Brand tiers and specialty in SBC order.
COOP_RETAIL = {
    "ACCESS": [(65, 300, 350), (65, 300, 350), (35, 225, 250), (25, 200, 220)],
    "LINK": [(65, 300, 350), (65, 250, 300), (30, 120, 150), (20, 100, 120)],
}


def attach_coop(plans, source):
    roster = {}
    for row in source:
        if (
            2027 in row["years"]
            and row["plan_id_type"] == "HIOS-PLAN-ID"
            and row["formulary_url"] == COOP_FORMULARY
        ):
            roster.setdefault((row["marketing_name"], row["summary_url"]), set()).add(
                row["plan_id"]
            )
    ids = set()
    for plan in plans:
        if plan["issuer"] != "Mountain Health CO-OP":
            continue
        name = plan["name"]
        summary = plan["links"]["Summary of benefits"]
        (pid,) = roster[name, summary]
        if not re.fullmatch(r"38128ID\d{7}", pid):
            raise ValueError(pid)
        plan.update(id=pid, localId=False, previousId=plan["id"])
        plan["links"]["Drug list"] = (
            "https://cbg.adaptiverx.com/webSearch/index?key=8F02B26A288102C27BAC82D14C006C6FC54D480F80409B68D1EFFB8E6687A341"
        )
        ids.add(pid)
        fees = (
            COOP_RETAIL[plan["network"]]
            if plan["metal"] == "Silver"
            else [
                (45, 250, 300) if plan["metal"] in ("Gold", "Platinum") else ("0d",) * 3
            ]
        )
        targets = [plan]
        for suffix, percent in zip(("04", "05", "06"), ("73", "87", "94"), strict=True):
            if plan["metal"] != "Silver":
                break
            variant = plan["variants"][suffix]
            if roster[name + " " + percent, variant["summary"]] != {pid}:
                raise ValueError(pid)
            targets.append(variant)
        for target, charges in zip(targets, fees, strict=True):
            for tier, cost in zip(
                (
                    "Preferred brand drugs",
                    "Non-preferred brand drugs",
                    "Specialty drugs",
                ),
                charges,
                strict=True,
            ):
                target["benefits"][tier] = rule(cost)
    if len(ids) != 11:
        raise ValueError("Review Idaho CO-OP plan roster")


def build(cache):
    texts = documents(cache)
    rates = luke_rates(cache)
    plans = {}
    output = {}
    listings = {}
    for fips, (county, area, _) in json.loads(
        (SITE / "data/ID.json").read_bytes()
    ).items():
        number = (int(fips[-3:]) + 1) // 2
        url = BASE.format(number)
        page = fetch(cache / f"{number}.html", url).read_text()
        rows = []
        for issuer, name, metal, cents in parse(page, county):
            key = issuer, name, metal
            if key not in plans:
                plans[key] = base_plan(*key, texts)
            p = plans[key]
            band = rates.get((p["id"], area))
            if band is None:
                band = [(cents * k + 639) // 1278 for k in AGE]
            assert band[26] == cents and 10000 < cents < 250000
            rows.append((p, band))
        listings[fips] = (area, url, rows)
    attach_coop(
        plans.values(),
        json.loads(fetch(cache / "38128_ID_Plans_2027.json", COOP_PLANS).read_bytes()),
    )
    attach(cache / "selecthealth", "ID", plans.values())
    for fips, (area, url, rows) in listings.items():
        assert rows and len(rows) == len({p["id"] for p, _ in rows})
        output[fips] = {
            "year": 2027,
            "plans": [
                {
                    **p,
                    "rates": {area: band},
                    "links": {**p["links"], "County rates": url},
                }
                for p, band in rows
            ],
        }
    assert len(output) == 44 and len(plans) == 143
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    for fips, doc in build(parser.parse_args().cache).items():
        save(SITE / "data/ID27" / (fips + ".json"), doc)

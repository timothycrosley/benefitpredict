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
else:
    from national import SITE, save
    from national_oregon import CURVE
    from national_sbc import examples, fetch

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
SELECT = {
    7750: (11500, 1950, "30d", "70d", "70d", "600d", "75d", "50%d"),
    12000: (12000, None, "45", "125", "125", "0d", "75", "0d"),
    8700: (8700, None, "0d", "0d", "0d", "0d", "0d", "0d"),
    7500: (11000, 2500, "40", "90d", "70", "600d", "75", "50%d"),
    6000: (12000, 2500, "50", "100", "60d", "600d", "0d", "50%d"),
    5500: (9900, 2500, "30", "55", "55", "600d", "40", "200d"),
    4500: (9900, 1500, "30", "75", "75", "400d", "65", "50%d"),
    3500: (9900, 2200, "30", "70", "70", "500d", "45", "50%d"),
    0: (9900, 3500, "35", "70", "70", "1000", "40", "500"),
    1500: (9000, 400, "15", "40", "40", "400d", "0", "20%d"),
    1450: (9000, 500, "20", "40", "40", "400d", "0", "20%d"),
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
SELECT_SILVER = {
    5500: [
        (5000, 9000, 25, 40, "400d", 20, "200d", 2500, 5, 25),
        (3500, 3250, 15, 35, "350d", 10, "150d", 250, 5, 10),
        (0, 3250, 10, 20, 150, 5, 100, 0, 0, 10),
    ],
    4500: [
        (3600, 8900, 15, 50, "350d", 60, "40%d", 1500, 5, 25),
        (1500, 3400, 0, 40, "300d", 25, "30%d", 350, 5, 10),
        (0, 3400, 0, 30, 150, 15, 0, 0, 0, 5),
    ],
    3500: [
        (3000, 9000, 20, 60, "450d", 45, "40%d", 1500, 5, 25),
        (500, 3500, 10, 30, "350d", 15, "30%d", 200, 5, 20),
        (0, 3250, 0, 20, 150, 15, "20%", 0, 0, 10),
    ],
    0: [
        (0, 9300, 35, 70, 1000, 25, 475, 3500, 5, 25),
        (0, 3400, 15, 50, 400, 20, 275, 700, 5, 15),
        (0, 2000, 5, 40, 150, 0, 125, 0, 0, 5),
    ],
}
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


def reductions(plan, texts):
    issuer = plan["issuer"]
    base = plan["ded"][0]
    variants = {}
    for i, (suffix, percent) in enumerate(
        zip(("04", "05", "06"), (73, 87, 94), strict=True)
    ):
        v = {"hsa": False}
        if issuer == "SelectHealth":
            d, m, pc, sp, er, lab, img, rx, t2, t3 = SELECT_SILVER[base][i]
            svc = benefits(v, d, m, pc, sp, sp, er, lab, img, rx=rx)
            svc["Tier 2 drugs"] = rule(t2)
            svc["Tier 3 drugs"] = rule(t3)
            key = "select"
        elif issuer.startswith("Blue Cross"):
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
        v["summary"] = DOCS[key][0] + ("#page=2" if key == "select" else "")
        v["examples"] = [None] * 3 if key == "select" else examples(texts[key])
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
        links["Plan comparison"] = DOCS["select"][0]
        p["network"] = name.removeprefix("Select Health ").split()[0]
        ded = 0 if "Copay" in name else int(re.search(r"\d+", name)[0])
        limit, rx, *fees = SELECT[ded]
        svc = benefits(p, ded, limit, *fees, rx=rx)
        svc["Outpatient mental health"] = (
            rule("25") if ded == 1500 else svc["Primary care"]
        )
        svc["Tier 2 drugs"] = rule(
            "0d" if ded == 8700 else "15" if metal == "Bronze" else "5"
        )
        svc["Tier 3 drugs"] = rule(
            "0d" if ded == 8700 else "35" if metal == "Bronze" else "25"
        )
        p["includes"] = ["$0 eligible virtual medical visits"]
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


def build(cache):
    texts = documents(cache)
    rates = luke_rates(cache)
    plans = {}
    output = {}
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
            rows.append(
                {
                    **p,
                    "rates": {area: band},
                    "links": {**p["links"], "County rates": url},
                }
            )
        assert rows and len(rows) == len({p["id"] for p in rows})
        output[fips] = {"year": 2027, "plans": rows}
    assert len(output) == 44 and len(plans) == 143
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    for fips, doc in build(parser.parse_args().cache).items():
        save(SITE / "data/ID27" / (fips + ".json"), doc)

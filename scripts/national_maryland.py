"""Build Maryland's 2027 catalog from the regulator's approved rate decisions."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlencode

from bs4 import BeautifulSoup

if __package__:
    from .national import SITE, save
    from .national_dc import fee, schedule
    from .national_kaiser_retail import apply_retail
    from .national_sbc import examples, fetch, numbers
else:
    from national import SITE, save
    from national_dc import fee, schedule
    from national_kaiser_retail import apply_retail
    from national_sbc import examples, fetch, numbers

MIA = "https://www.apps.insurance.maryland.gov/ACARateDisclosure/AllRecentDecision.aspx"
MHBE = "https://stg-mhbe-www-ak.marylandhbe.com/wp-content/uploads/2026/"
STANDARD = MHBE + "04/Final-2027-Plan-Certification-Standards.pdf"
PUBLIC_STANDARD = STANDARD.replace("stg-mhbe-www-ak.", "www.")
LAND = MHBE + "09/2027-Individual-Market-Plan-Landscape.pdf"
CF = "https://individual.carefirst.com/carefirst-resources/pdf/benefits-comparison-chart-md-2027-cds1217.pdf"
KP = "https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/"
GUIDE = KP + "brochure/on-individual-family-plan-brochure-md-en-2027.pdf"
SBC = KP + "summary-of-benefits/mas/md/individual-family/2027/"
FILINGS = {
    "CFAP-134943286": "28137",
    "CFAP-134943320": "94084",
    "CFAP-134943345": "45532",
    "KPMA-134943015": "90296",
    "UHLC-134949793": "72375",
    "ATEM-134947362": "72545",
}
HASHES = json.loads(
    Path(__file__).with_name("national_maryland_sources.json").read_bytes()
)
# Map the on-exchange pages in CareFirst's rate exhibits to the standard
# component IDs in section 1 of the same decision's unified template.
BLUE = ["03", "04", "16", "17", "18", "19", "21", "22", "24", "26"]
PPO = ["07", "08", "10", "11"]
KAISER_COUNTIES = {
    "24003",
    "24005",
    "24009",
    "24013",
    "24017",
    "24021",
    "24025",
    "24027",
    "24031",
    "24033",
    "24510",
}
PARTIAL = {"24009", "24017", "24021"}


def post(page, link):
    fields = {
        e["name"]: e.get("value", "") for e in page.select("input[type=hidden][name]")
    }
    target, arg = re.findall("'([^']*)'", link["href"])
    fields.update(__EVENTTARGET=target, __EVENTARGUMENT=arg)
    return subprocess.check_output(
        [
            "curl",
            "-fsS",
            "--max-time",
            "90",
            "--retry",
            "2",
            "--max-filesize",
            "35000000",
            "--data-binary",
            "@-",
            MIA,
        ],
        input=urlencode(fields).encode(),
    )


def download(cache):
    missing = {
        k for k in HASHES if k.split(".")[0] in FILINGS and not (cache / k).is_file()
    }
    if not missing:
        return
    raw = subprocess.check_output(
        ["curl", "-fsS", "--max-time", "60", "--retry", "2", MIA]
    )
    for n in range(1, 11):
        page = BeautifulSoup(raw, "html.parser")
        for row in page.select("tr"):
            text = " ".join(row.stripped_strings)
            if (
                not text.startswith("SERFF Tracking Number:")
                or "Type of Insurance: Maryland Individual" not in text
            ):
                continue
            filing = text.split()[3]
            if filing not in FILINGS:
                continue
            for a in row.select('a[href*="gv_Doc"]'):
                label = a.get_text().lower()
                for keyword, kind in (
                    ("rate table", "rates"),
                    ("unified rate", "urrt"),
                    ("actuarial", "memo"),
                ):
                    key = filing + "." + kind
                    if key not in missing or keyword not in label:
                        continue
                    data = post(page, a)
                    if not data.startswith(b"%PDF"):
                        raise ValueError(key)
                    (cache / key).write_bytes(data)
                    missing.remove(key)
        if not missing:
            return
        link = page.find("a", string=str(n + 1))
        if not link:
            break
        raw = post(page, link)
    raise ValueError(f"Missing Maryland decisions: {sorted(missing)}")


def document(cache, key, url=None):
    path = fetch(cache / key, url) if url else cache / key
    text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[key]:
        raise ValueError("Review updated filing " + key)
    return text


def active(raw):
    def field(label):
        (line,) = [s for s in raw.splitlines() if label in " ".join(s.split())]
        return " ".join(line.split()).split(label)[1].split()

    return {
        pid: metal
        for pid, metal, kind, on in zip(
            field("1.4 Plan ID (Standard Component ID)"),
            field("1.5 Metal"),
            field("1.7 Plan Category"),
            field("1.9 Exchange Plan?"),
            strict=True,
        )
        if on == "Yes" and kind != "Terminated"
    }


def parse_bands(page, width=1):
    rows = []
    for line in page.splitlines():
        line = " ".join(line.split())
        m = re.search(
            r"(?:^| )(0-14|[1-6]\d|64\+|64 and over|14 and Under) ((?:\$?[\d,]+\.\d{2} *)+)$",
            line,
        )
        if not m:
            continue
        age, values = m.groups()
        age = {
            "0-14": "14",
            "14 and Under": "14",
            "64+": "64",
            "64 and over": "64",
        }.get(age, age)
        assert int(age) == 14 + len(rows), line
        row = [int(re.sub(r"[$,.]", "", v)) for v in values.split()]
        assert len(row) == width, line
        rows.append(row)
    assert len(rows) == 51, len(rows)
    for col in zip(*rows, strict=True):
        assert sorted(col) == list(col) and abs(col[-1] - 3 * col[7]) <= 2
        yield list(col)


def rates(cache, filing):
    prefix = FILINGS[filing]
    eligible = active(document(cache, filing + ".urrt"))
    pages = document(cache, filing + ".rates").split("\f")
    rows = {}
    if prefix == "90296":
        on = [p for p in pages if "All Other Plans: On Exchange" in " ".join(p.split())]
        assert on and len({" ".join(p.split()) for p in on}) == 1
        ids = re.findall(r"90296MD\d{7}", on[0])
        for pid, band in zip(ids, parse_bands(on[0], 10), strict=True):
            rows[pid] = ("", band)
    elif prefix == "72545":
        for pid, name, page in zip(
            re.findall(r"72545MD\d{7}", pages[0]),
            [l[14:].strip() for l in pages[0].splitlines() if l.startswith("72545MD")],
            [p for p in pages[1:] if p.strip()],
            strict=True,
        ):
            assert name in " ".join(page.split())
            rows[pid] = (name, next(parse_bands(page)))
    elif prefix == "72375":
        for p in pages[2:]:
            m = re.search(
                r"HIOS ID\s+(72375MD\d{7})\s+Marketing Plan Name:\s*([^\n]+)", p
            )
            if m and m[1] in eligible:
                rows[m[1]] = (m[2].strip(), next(parse_bands(p)))
    else:
        ids = (
            ["04", "18", "16", "17", "19", "22", "24", "03", "21", "26"]
            if prefix == "28137"
            else ["07", "08", "11", "10"]
        )
        assert sorted(ids) == (BLUE if prefix == "28137" else PPO)
        for suffix, page in zip(ids, pages[4 : 4 + len(ids)], strict=True):
            (pid,) = [k for k in eligible if k.endswith(suffix)]
            name = (
                " ".join(page.split())
                .split("On Exchange ")[1]
                .split(" Proposed Monthly")[0]
            )
            rows[pid] = (name, next(parse_bands(page)))
    assert rows.keys() == eligible.keys(), (prefix, rows.keys() ^ eligible.keys())
    for pid, (name, band) in rows.items():
        metal = eligible[pid]
        assert (
            not name
            or metal in name
            or (metal == "Catastrophic" and "Young Adult" in name)
        )
        yield pid, name, metal, band


# Statewide Value designs, pp. 12-15. Separate pharmacy out-of-pocket
# limits and separate family accumulators matter for larger households.
VALUE = {
    "Bronze": (11110, 0, 11110, 0, [35, 110, 75, "0d", 55, 150, "0d", 25, "0d"]),
    "Gold": (1300, 150, 9700, 700, [10, 40, 40, "450d", 40, 60, "400d", 10, 35]),
    "Silver": (
        4500,
        750,
        9300,
        1650,
        [35, 110, 75, "500d", 45, 150, "600d", 25, "75d"],
    ),
    "04": (4500, 750, 7600, 1500, [35, 110, 75, "500d", 45, 150, "600d", 25, "75d"]),
    "05": (1125, 200, 3300, 700, [10, 35, 30, "150d", 25, 50, "350d", 6, "25d"]),
    "06": (0, 0, 3300, 700, [5, 30, 15, 110, 20, 45, 175, 0, 15]),
}


def value_plan(key):
    ded, rx, cap, rxcap, fees = VALUE[key]
    p = schedule(ded, 0, cap, cap * 2, fees)
    if rxcap:
        p["ded"].append(rx)
        p["family"]["ded"].append([rx, 2 * rx])
        p["max"].append(rxcap)
        p["family"]["max"].append([rxcap, 2 * rxcap])
    svc = p["benefits"]
    for label in ("Physical therapy", "Occupational therapy", "Speech therapy"):
        svc[label] = svc["Primary care"]
    svc["Durable medical equipment"] = fee(
        {
            "Bronze": "0d",
            "Gold": "20%d",
            "Silver": "30%d",
            "04": "30%d",
            "05": "20%d",
            "06": "10%",
        }[key]
    )
    return p


# Plan-specific non-Value office and freestanding benefits. Fees use
# national_dc.schedule's service order and 'd' for after deductible.
CF_DESIGNS = {
    12000: (12000, ["0d"] * 9),
    6100: (10600, [40, "50d", 70, "40%d", "25d", "55d", "250d", 20, "50d"]),
    6550: (8600, ["30d", "40d", "60d", "300d", "25d", "55d", "250d", "10d", "50d"]),
    2500: (11150, [40, "50d", 70, "40%d", "40%d", "40%d", "40%d", 20, "40%d"]),
    3700: (7750, ["30d", "40d", "60d", "300d", "25d", "55d", "250d", "10d", "50d"]),
    1750: (8550, [0, 40, 50, "300d", "15d", "65d", "250d", 10, "50d"]),
    0: (10000, [30, 65, 80, 500, 30, 65, 250, 15, 50]),
}
KP_DESIGNS = {
    "01-01": [20, 40, 40, 750, 30, 65, 500, 15, 55],
    "07-01": ["0d"] * 9,
    "09-01": ["0d"] * 9,
    "11-01": [40, "50d", "50d", "40%d", "40%d", "40%d", "40%d", 20, "40%d"],
    "12-01": [40, 60, 60, "35%d", 50, 70, "35%d", 30, 60],
    "12-04": [35, 55, 55, "35%d", 40, 55, "35%d", 25, 60],
    "12-05": [15, 40, 40, "35%", 40, 40, "35%", 15, 60],
    "12-06": [0, 15, 15, "30%", 5, 15, "30%", 0, 15],
    "13-01": [20, 40, 40, "35%d", 50, 70, "35%d", 15, "55d"],
    "16-01": ["45d", "65d", "65d", "30%d", "75d", "30%d", "30%d", 15, "50d"],
    "16-04": ["45d", "65d", "65d", "20%d", "65d", "20%d", "20%d", 10, "50d"],
    "16-05": ["35d", "55d", "55d", "20%d", "55d", "20%d", "20%d", 10, "30d"],
    "16-06": [15, 40, 40, "20%", 45, "20%", "20%", 0, 20],
}


def kaiser(cache, p):
    pid = p["id"]
    p.update(network="Signature", referral="Yes, with exceptions")
    p["links"]["Enrollment guide"] = GUIDE + "#page=20"
    for suffix in ["01", "04", "05", "06"] if p["metal"] == "Silver" else ["01"]:
        key = pid + "-" + suffix + "-en-2027.pdf"
        url = SBC + key
        text = " ".join(document(cache, "kp/" + key, url).split())
        assert "01/01/2027" in text and "Do you need a referral to Yes" in text
        name = re.search(r"KP MD .+?(?= Coverage for:)", text)[0]
        values = numbers(
            text.split("What is the overall")[1].split("What is not included")[0]
        )
        d = values.pop(0)
        if d:
            assert values.pop(0) == 2 * d
        if "Value" in name:
            changes = value_plan(p["metal"] if suffix == "01" else suffix)
            assert (
                changes["ded"][0] == d
                and changes["max"] == values[-2 * len(changes["max"]) :: 2]
            )
        else:
            rx = values.pop(0) if len(values) == 3 else 0
            cap, group = values
            changes = schedule(d, rx, cap, group, KP_DESIGNS[pid[-2:] + "-" + suffix])
        apply_retail(cache, pid, suffix, changes, url)
        changes["examples"] = examples(text)
        if suffix == "01":
            p.update(changes, name=name)
            p["links"]["Summary of benefits"] = url
        else:
            p.setdefault("variants", {})[suffix] = {
                **changes,
                "summary": url,
                "hsa": False,
            }
    if pid.endswith(("07", "16")):
        n = 3 if pid.endswith("07") else 1
        p.update(
            freeVisits={"Primary care": n, "Outpatient mental health": n},
            sharedVisits=True,
        )


# Maryland individual on-exchange summaries, 2027 base designs, pages 1–5.
# Require both the approved product name and the reviewed document hash.
WELLPOINT = {
    "72545MD0010001": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialBronze6500HSA0VirtualPCPIncentives/A5RJ/English/DG166712094739.pdf",
    "72545MD0010002": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialBronze5900HSA0VirtualPCPIncentives/A5RX/English/DG166712094714.pdf",
    "72545MD0010003": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialBronzeValue11110HSA0VirtualPCPIncentives/A5R9/English/DG166712094710.pdf",
    "72545MD0010004": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialCatastrophicHSA0VirtualPCPIncentives/A5RG/English/DG166712094726.pdf",
    "72545MD0010005": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialGold15000VirtualPCPIncentives/A5SK/English/DG166712094745.pdf",
    "72545MD0010006": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialGold8000VirtualPCPIncentives/A5RU/English/DG166712094743.pdf",
    "72545MD0010007": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialGoldValue13000VirtualPCPIncentives/A5RD/English/DG166712094742.pdf",
    "72545MD0010008": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialSilverValue45000VirtualPCPIncentives/A5RM/English/DG166712094737.pdf",
    "72545MD0010009": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialSilver45000VirtualPCPIncentives/A5SG/English/DG166712094687.pdf",
    "72545MD0010010": "https://sbc.wellpoint.com/dpsdeeplink/deepLink/WellpointEssentialSilver30000VirtualPCPIncentives/A5S3/English/DG166712094720.pdf",
}
# Coinsurance after deductible, primary/mental office, specialist, urgent.
# Gold 800 contract confirms both $0 office visits waive the deductible.
WELLPOINT_FEES = {
    "A5RJ": ("40%d", "40%d", "40%d", "50d"),
    "A5RX": ("40%d", 35, 100, 50),
    "A5RG": ("0d", "0d", "0d", "0d"),
    "A5SK": ("35%d", 25, 50, 40),
    "A5RU": ("30%d", 0, 55, 35),
    "A5SG": ("20%d", 25, 75, 50),
    "A5S3": ("40%d", 20, 75, 45),
}


def wellpoint(cache, p):
    url = WELLPOINT[p["id"]]
    code = url.split("/")[-3]
    text = " ".join(document(cache, f"sbcs/{code}.pdf", url).split())
    contract = f"https://eoc.wellpoint.com/eocdps/{code}IND01012027"
    for marker in (
        f"MD/IND/{p['name']}/{code}/01-27",
        contract,
        "01/01/2027",
        "12/31/2027",
        "without a referral",
    ):
        if marker not in text:
            raise ValueError(f"Review {code} for {marker}")
    p["links"].update({"Summary of benefits": url, "Plan contract": contract})
    p.update(referral="No", examples=examples(text))
    if "Value" in p["name"]:
        return  # Maryland standard design includes separate pharmacy rules.
    for field in ("ded", "max"):
        (amount,) = p[field]
        if f"${amount:,}/person" not in text or f"${2 * amount:,}/family" not in text:
            raise ValueError(f"Review {code} {field}")
        p.setdefault("family", {})[field] = [[amount, 2 * amount]]
    pct, primary, specialist, urgent = WELLPOINT_FEES[code]
    p["benefits"] = {
        k: fee(pct)
        for k in (
            "Emergency room",
            "Imaging",
            "Lab tests",
            "X-rays",
            "Medical equipment",
            "Rehabilitative PT and OT",
            "Inpatient mental health",
            "Inpatient hospital stay",
            "Inpatient physician and surgery fees",
            "Outpatient facility fee",
            "Outpatient surgery professional fee",
        )
    }
    p["benefits"].update(
        {
            "Primary care": fee(primary),
            "Outpatient mental health": fee(primary),
            "Specialist": fee(specialist),
            "Urgent care": fee(urgent),
            "Eligible preventive care": fee(0),
        }
    )
    p["limits"] = {
        "Outpatient mental health": {
            "note": "Office visits only. Other outpatient services have separate cost sharing."
        }
    }
    if code == "A5RG":
        p.update(
            freeVisits={"Primary care": 3, "Outpatient mental health": 3},
            sharedVisits=True,
        )


def make_plan(cache, filing, pid, name, metal, band, well):
    prefix = pid[:5]
    p = {
        "id": pid,
        "name": name,
        "metal": metal,
        "type": "PPO" if "PPO" in name else "HMO",
        "network": "",
        "referral": "Check plan",
        "ded": [None],
        "max": [None],
        "benefits": {},
        "examples": [None] * 3,
        "ehb": 1,
        "links": {"Approved rates · " + filing: MIA},
    }
    if prefix == "90296":
        p["issuer"] = "Kaiser Permanente"
        kaiser(cache, p)
    elif filing.startswith("CFAP"):
        p.update(
            issuer="CareFirst BlueCross BlueShield",
            network=name.split(" Value")[0]
            if " Value" in name
            else " ".join(name.split()[:2]),
        )
        p["links"]["Plan comparison"] = CF
        if "Referral" in name:
            p["referral"] = "Yes"
        if "Value" not in name:
            d = int(re.search(r"\d+", name)[0])
            cap, fees = CF_DESIGNS[d]
            p.update(schedule(d, 150 if d == 1750 else 0, cap, 2 * cap, fees))
            if d == 12000:
                p["freeVisits"] = {"Primary care": 3}
                del p["benefits"]["Outpatient mental health"]
            else:
                p["benefits"]["Selected virtual primary care"] = fee(
                    "0d" if "HSA" in name else 0
                )
                p["includes"] = [
                    "Selected Virtual Connect Plus providers at $0"
                    + (" after deductible" if "HSA" in name else "")
                ]
    elif prefix == "72545":
        p.update(issuer="Wellpoint Maryland", network="Wellpoint Essential")
        m = re.search(pid + r"\s+\w+\s+HMO\s+\$([\d,]+)\s+\$([\d,]+)", well)
        p.update(ded=[int(m[1].replace(",", ""))], max=[int(m[2].replace(",", ""))])
        p["includes"] = [
            "$0 virtual primary care · check participating providers",
            "Member incentives",
        ]
    else:
        assert prefix == "72375"
        p["links"]["UHC benefit search"] = (
            "https://www.uhc.com/agents-brokers/aca-marketplace-plans/sbc-coc-search-tool"
        )
        p.update(issuer="UnitedHealthcare", network="Optimum Choice")
        if "$0 Virtual UC" in name:
            p["includes"] = ["$0 virtual urgent care · check participating providers"]
    if "Value" in p["name"]:
        p["links"]["Maryland Value benefits"] = PUBLIC_STANDARD + "#page=12"
        p["includes"] = [
            "$0 for select diabetes services with a primary diabetes diagnosis"
        ]
        if prefix != "90296":
            p.update(value_plan(metal))
            if metal == "Silver":
                p["variants"] = {
                    k: {
                        **value_plan(k),
                        "examples": [None] * 3,
                        "summary": PUBLIC_STANDARD + "#page=14",
                        "hsa": False,
                    }
                    for k in ("04", "05", "06")
                }
    if prefix == "72545":
        wellpoint(cache, p)
    if metal == "Silver" and "variants" not in p:
        p["unverifiedCSR"] = True
    p["hsa"] = metal in ("Catastrophic", "Bronze") or "HSA" in p["name"]
    return p, band


def service_zips(raw):
    page = raw.split("ZIP codes for Maryland")[1].split("\f")[0]
    zips = set()
    for start, end in re.findall(r"\b(2\d{4})(?:–(\d\d))?", page):
        zips.update(
            str(n)
            for n in range(int(start), int(start[:3] + end if end else start) + 1)
        )
    assert len(zips) > 300
    return sorted(zips)


def build(cache):
    cache.mkdir(parents=True, exist_ok=True)
    download(cache)
    for key, url in [
        ("standard.pdf", STANDARD),
        ("plans.pdf", LAND),
        ("chart.pdf", CF),
    ]:
        assert "2027" in document(cache, key, url)
    zips = service_zips(document(cache, "guide.pdf", GUIDE))
    well = document(cache, "ATEM-134947362.memo")
    products = [
        make_plan(cache, f, *row, well) for f in FILINGS for row in rates(cache, f)
    ]
    assert len(products) == len({p["id"] for p, _ in products}) == 47
    out = {}
    for code, (_, area, archive) in json.loads(
        (SITE / "data/MD.json").read_bytes()
    ).items():
        plans = []
        if code in PARTIAL:
            previous = json.loads((SITE / "data/MD" / (archive + ".json")).read_bytes())
            (county_zips,) = {
                tuple(p["zips"])
                for p in previous["plans"]
                if p["id"].startswith("90296")
            }
            allowed = sorted(set(county_zips).intersection(zips))
            assert allowed
        for p, band in products:
            # The two legal entities offer identical PPO designs. Continue
            # the CMS allocation in Montgomery and Prince George's counties.
            if p["type"] == "PPO" and (
                p["id"].startswith("94084") != (code in ("24031", "24033"))
            ):
                continue
            row = {**p, "rates": {area: band}}
            if p["id"].startswith("90296"):
                if code not in KAISER_COUNTIES:
                    continue
                if code in PARTIAL:
                    row["zips"] = allowed
            plans.append(row)
        assert len(plans) == (43 if code in KAISER_COUNTIES else 33)
        out[code] = {"year": 2027, "plans": plans}
    assert len(out) == 24
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    for code, data in build(parser.parse_args().cache).items():
        save(SITE / "data/MD27" / (code + ".json"), data)

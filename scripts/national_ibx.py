"""Independence Blue Cross 2027 individual guide, standard and reduced Silver grids."""

import hashlib
import re
import subprocess
import xml.etree.ElementTree as ET

if __package__:
    from .national_sbc import fetch
else:
    from national_sbc import fetch

URL = "https://www.ibx.com/pdfs/find-a-plan/individuals/2027-plan-overview-brochure.pdf"
SHA = "0816e053831b556a5c0d89e181eedb172df39d1d7c46bbff61d6e26c0b00b421"
# PDF pages, two higher than the printed page numbers. Skip OFF-only designs.
BASE = {
    "31609PA0070002": 21,
    "31609PA0070011": 22,
    "31609PA0070012": 23,
    "31609PA0160010": 24,
    "33871PA0040002": 25,
    "33871PA0040005": 26,
    "33871PA0040019": 27,
    "33871PA0040017": 28,
    "31609PA0070003": 29,
    "33871PA0040006": 31,
    "33871PA0040010": 32,
    "33871PA0040015": 33,
    "33871PA0040016": 36,
    "33871PA0040018": 37,
    "31609PA0160011": 39,
    "31609PA0070004": 41,
    "31609PA0160005": 42,
    "31609PA0160009": 43,
    "31609PA0160006": 44,
    "33871PA0040014": 45,
    "33871PA0040027": 46,
    "31609PA0160012": 47,
    "31609PA0160001": 48,
}
SILVER = [29, 31, 32, 33, 36, 37, 39]


def guide(cache):
    pdf = fetch(cache / "ibx.pdf", URL)
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != SHA:
        raise ValueError("Review new IBX grid layout, network tiers and footnotes")
    raw = subprocess.check_output(["pdftotext", "-bbox", pdf, "-"], text=True)
    root = ET.fromstring("".join(c for c in raw if ord(c) >= 32))
    return [
        [
            (float(w.get("xMin")), float(w.get("yMin")), w.text)
            for w in p.findall("./{*}word")
        ]
        for p in root.findall(".//{*}page")
    ]


def column(words, name):
    title = " ".join(v for x, y, v in words if y < 66 and x > 251).replace("®", "")
    if name not in " ".join(title.split()):
        raise ValueError((name, title))
    # The first in-network column moves on some reduced grids. Anchor to
    # the deductible or maximum, stopping before Tier 2 or out-of-network.
    start = min(
        x for x, y, v in words if 200 < x < 360 and v.startswith("$") and 80 < y < 145
    )
    lines = {}
    for x, y, v in sorted(words, key=lambda w: w[0]):
        if start - 2 < x < start + 99 and 77 < y < 645:
            lines.setdefault(round(y), []).append(v)
    rows = []
    for y in sorted(lines):
        v = " ".join(lines[y])
        if v.startswith(("Tier", "copay", "ded,", "Visits 4")) or v == "7":
            continue
        if rows and rows[-1].endswith("/"):
            rows[-1] += v
        else:
            rows.append(v)
    if len(rows) != 31:
        raise ValueError((name, rows))
    return rows


def pair(value):
    parts = [int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", value)]
    if parts == [0]:
        return [0, 0]
    if len(parts) != 2 or parts[1] != 2 * parts[0]:
        raise ValueError(value)
    return parts


def charge(value):
    after = "after ded" in value or value.startswith("Subject to ded and ")
    value = (
        value.replace("Subject to ded and ", "")
        .replace(" copay", "")
        .replace(", no ded", "")
        .replace(" after ded", "")
        .replace(" max/fill", "")
        .replace(",", "")
    )
    if not re.fullmatch(r"(\$\d+|\d+%( up to \$\d+)?)", value):
        raise ValueError(value)
    if value in ("$0", "0%"):
        value = "No Charge"
    return value + (" after deductible" if after else "")


def design(words, name, page):
    r = column(words, name)
    ded = [pair(r[0])]
    cap = pair(r[2])
    if r[25] not in ("Integrated with medical ded", "None", "$0"):
        ded.append(pair(r[25]))
    b = {}
    for idx, key in [
        (3, "Eligible preventive care"),
        (4, "Screening colonoscopy at Preventive Plus provider"),
        (5, "Screening colonoscopy (hospital)"),
        (7, "Specialist"),
        (8, "Retail clinic"),
        (10, "Urgent care"),
        (11, "Chiropractic care"),
        (14, "Inpatient physician and surgery fees"),
        (15, "Emergency room"),
        (20, "Medical equipment"),
        (26, "Preferred generic drugs"),
        (27, "Generic drugs"),
        (28, "Preferred brand drugs"),
        (29, "Non-preferred drugs"),
        (30, "Specialty drugs"),
    ]:
        b[key] = charge(r[idx].split("/")[0] if idx == 7 else r[idx])
    for idx, key in [
        (12, "Rehabilitative PT and OT"),
        (16, "X-rays"),
        (17, "Imaging"),
        (23, "Outpatient facility fee"),
        (24, "Lab tests"),
    ]:
        values = r[idx].split("/")
        b[key] = charge(values[0])
        if len(values) == 2:
            b[key + " (hospital)"] = charge(values[1])
        elif page != 24 or idx not in (16, 17):
            raise ValueError((page, key))
    for idx, key in [(13, "Inpatient hospital stay"), (22, "Inpatient mental health")]:
        # A daily copayment capped at five days cannot price an entire admission.
        if "day" not in r[idx]:
            b[key] = charge(r[idx])
    result = {
        "benefits": b,
        "ded": [v[0] for v in ded],
        "max": [cap[0]],
        "family": {"ded": ded, "max": [cap]},
        "limits": {
            key: {"quantity": qty, "unit": "Visit(s) per Year"}
            for key, qty in [
                ("Chiropractic care", 20),
                ("Rehabilitative PT and OT", 30),
                ("Rehabilitative PT and OT (hospital)", 30),
            ]
        },
    }
    for key in ("Rehabilitative PT and OT", "Rehabilitative PT and OT (hospital)"):
        result["limits"][key]["pool"] = "PT and OT"
    if page == 48:
        result["initialCopays"] = {
            "Primary care": [3, 50],
            "Outpatient mental health": [3, 0],
        }
        b["Primary care"] = b["Outpatient mental health"] = "No Charge after deductible"
    else:
        b["Primary care"] = charge(r[6].split("/")[0])
        b["Outpatient mental health"] = charge(r[21].split("/")[0])
        if charge(r[9]) != "No Charge":
            raise ValueError(page)
        result["virtualCare"] = {
            "Outpatient mental health": "Teladoc Health telebehavioral health"
        }
    return result


def attach(plan, pages):
    page = BASE[plan["id"]]
    name = plan["name"]
    data = design(pages[page - 1], name, page)
    if page != 48 and (plan["ded"][0] != data["ded"][0] or plan["max"] != data["max"]):
        raise ValueError((name, plan["ded"], plan["max"]))
    plan.update(data)
    plan["links"].pop("Filed benefits", None)
    plan["links"]["Summary of benefits"] = URL + "#page=" + str(page)
    # Guide comparison grids, PDF pages 11–14. Catastrophic is not in
    # those grids. Pharmacy footnote 15 also applies on page 48.
    plan["ibxPharmacy"] = (
        "Standard" if page in (21, 22, 23, 24, 25, 28) else "Preferred"
    )
    if page != 48:
        plan["referral"] = "Yes" if plan["type"] == "HMO" else "No"
        if plan["type"] in ("PPO", "EPO"):
            plan["network"] = "Personal Choice · National BlueCard"
            chart = {"Gold": 11, "Silver": 12, "Bronze": 14}[plan["metal"]]
            plan["ibxTravel"] = URL + "#page=" + str(chart)
    if "Proactive" in name:
        plan["network"] = "Keystone HMO Proactive"
    if page in SILVER:
        plan.pop("unverifiedCSR", None)
        plan["variants"] = {}
        for suffix, first in [("04", 51), ("05", 58), ("06", 65)]:
            i = first + SILVER.index(page)
            plan["variants"][suffix] = {
                "summary": URL + "#page=" + str(i),
                **design(pages[i - 1], name, i),
            }

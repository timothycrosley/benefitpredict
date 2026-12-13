"""Verified Nevada individual marketplace schedules for Kaiser and Imperial."""

import hashlib
import json
import re
import subprocess
from itertools import pairwise
from pathlib import Path

import pdfplumber

if __package__:
    from .national_sbc import KAISER, examples, fetch
else:
    from national_sbc import KAISER, examples, fetch

DOCS = json.loads(Path(__file__).with_suffix(".json").read_text())
KP = KAISER + "/nv/individual-family/2027/"
IMPERIAL = (
    "https://documents.imperialhealthplan.com/www/individual-and-family/CY-2027/nevada/"
)
EOC = "41094NV0030072-01"


def extract(page, kp, reduced):
    # Imperial reduced Silver shows IHCP first. Read the next column for ordinary in-network care.
    left, end, start, right = (
        (140, 266, 266, 409)
        if kp
        else (144, 270, 369, 482)
        if reduced
        else (161, 297, 297, 415)
    )
    words = page.extract_words()
    cuts = sorted(
        {
            round(x["top"])
            for x in page.edges
            if x["orientation"] == "h" and x["x0"] < start + 2 and x["x1"] > right - 2
        }
    )

    def cell(l, r, a, b):
        return " ".join(
            w["text"]
            for w in words
            if a < (w["top"] + w["bottom"]) / 2 < b and l < (w["x0"] + w["x1"]) / 2 < r
        )

    notes = 536 if kp else 581 if reduced else 541
    for a, b in pairwise(cuts):
        if b - a > 6:
            yield (
                cell(left, end, a, b),
                cell(start, right, a, b),
                cell(notes, 757, a, b),
            )


def charge(raw):
    # Use 30-day retail amounts and office-based mental health costs.
    s = raw.lower().rstrip(".").split(", other outpatient services:")[0]
    m = re.fullmatch(
        r"(no charge|\$\d+|\d+%)(?: coinsurance)?(?: \(retail(?: & mail order)?\)(?:; \$\d+ \(mail order\))?)?(?: (?:copay)?/ ?(?:prescription|visit|test))?(, deductible does not apply)?",
        s,
    )
    if not m:
        raise ValueError(raw)
    value = "No Charge" if m[1] in ("no charge", "$0", "0%") else m[1]
    return value + ("" if m[2] else " after deductible")


SERVICES = [
    ("Primary care visit", "Primary care"),
    ("Specialist visit", "Specialist"),
    ("Preventive care/", "Eligible preventive care"),
    ("Diagnostic test", "Lab tests"),
    ("Imaging (", "Imaging"),
    ("Generic drugs", "Generic drugs"),
    ("Preferred brand drugs", "Preferred brand drugs"),
    ("Non-preferred", "Non-preferred brand drugs"),
    ("Specialty drugs", "Specialty drugs"),
    ("Facility fee (e.g., ambulatory", "Outpatient facility fee"),
    ("Physician/surgeon", "Outpatient surgery professional fee"),
    ("Emergency room care", "Emergency room"),
    ("Emergency medical", "Emergency ambulance"),
    ("Urgent care", "Urgent care"),
    ("Facility fee (e.g., hospital", "Inpatient hospital stay"),
    ("Physician/surgeon", "Inpatient physician and surgery fees"),
    ("Outpatient services", "Outpatient mental health"),
    ("Durable medical equipment", "Durable medical equipment"),
]


def schedule(path, kp, reduced):
    with pdfplumber.open(path) as pdf:
        rows = [
            row
            for page in pdf.pages[1 : 4 if kp else 5]
            for row in extract(page, kp, reduced)
        ]
    if (
        reduced
        and not kp
        and not any(v.startswith("Non-IHCP In-Network") for _, v, _ in rows)
    ):
        raise ValueError(path)
    costs = {}
    approvals = {}
    # Keep order to distinguish the two physician/surgeon rows.
    it = iter(rows)
    for prefix, label in SERVICES:
        name, raw, note = next(row for row in it if row[0].startswith(prefix))
        if raw.endswith(("visit,", "does not")):
            (continuation,) = [
                b
                for a, b, _ in rows
                if not a and b in ("apply", "Deductible does not apply")
            ]
            raw += " " + continuation
        if name == "Non-preferred brand":
            (extra,) = [b for a, b, _ in rows if a == "drugs (Tier 4)"]
            raw += " " + extra
        if label == "Eligible preventive care" and raw == "No Charge":
            # Catastrophic SBC lacks the deductible exception. Leave this service unpriced.
            continue
        costs[label] = charge(raw)
        if label in (
            "Imaging",
            "Outpatient facility fee",
            "Outpatient surgery professional fee",
            "Inpatient hospital stay",
            "Inpatient physician and surgery fees",
            "Durable medical equipment",
        ):
            if "Some services may require prior authorization" in note:
                approvals[label] = (
                    "Some procedures need preapproval. Check the exact imaging service and site."
                )
            elif (
                "Prior authorization required" in note
                or "Preauthorization is required" in note
            ):
                approvals[label] = (
                    "The plan summary requires preapproval. Confirm it with your provider before scheduled care."
                )
    costs["X-rays"] = costs["Lab tests"]
    if not kp:
        # Imperial prints a single limitations cell across the facility and surgeon rows.
        for facility, professional in [
            ("Outpatient facility fee", "Outpatient surgery professional fee"),
            ("Inpatient hospital stay", "Inpatient physician and surgery fees"),
        ]:
            if professional in approvals:
                approvals[facility] = approvals[professional]
            if facility in approvals:
                approvals[professional] = approvals[facility]
    return {"benefits": costs, "summaryApprovals": approvals}


def silver_contract(text):
    # The Silver 6500 SBC prints the SENSIBLE plan's ID. Use the policy itself.
    if not all(
        t in text
        for t in [
            EOC,
            "General Med Urgent Care by Teladoc $0/Visit, Deductible does not apply",
            "$6,500/Individual",
            "$13,000/Family",
            "$50/Visit, Deductible does not apply",
            "Preventive Care/Screening/Immunization No Cost",
            "Generic Drugs (Tier 2) Deductible then $0 Copayment",
        ]
    ):
        raise ValueError(EOC)
    costs = {label: "No Charge after deductible" for _, label in SERVICES}
    costs.update(
        {
            "X-rays": costs["Lab tests"],
            "Urgent care": "$50",
            "Eligible preventive care": "No Charge",
        }
    )
    return {
        "ded": [6500],
        "max": [6500],
        "family": {"ded": [[6500, 13000]], "max": [[6500, 13000]]},
        "examples": [None] * 3,
        "benefits": costs,
        "virtualCare": {"Urgent care": "Teladoc general medical urgent care"},
    }


def read(cache, key, name):
    file, digest = DOCS[key]
    kp = key.startswith("41094NV")
    root = (
        KP.replace("/summary-of-benefits/", "/eoc/")
        if key == EOC
        else KP
        if kp
        else IMPERIAL
    )
    url = root + file
    path = fetch(cache / file, url)
    if (key != EOC and key not in file) or hashlib.sha256(
        path.read_bytes()
    ).hexdigest() != digest:
        raise ValueError("Review updated Nevada benefits " + url)
    raw = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    text = " ".join(raw.split())
    if key == EOC:
        return url, silver_contract(text)
    if not all(
        t in text
        for t in [
            "01/01/2027",
            "12/31/2027",
            "own individual deductible",
            "referral before you see the specialist",
        ]
    ):
        raise ValueError(key)
    if kp and (
        "HIOS ID: " + key not in text or "Yes, but you may self-refer" not in text
    ):
        raise ValueError(key)
    if not kp and (name not in text[:350] or "Plan Type: HMO" not in text[:350]):
        raise ValueError(key)
    reduced = not key.endswith("-01")
    if reduced and {"04": "73%", "05": "87%", "06": "94%"}[key[-2:]] not in text[:400]:
        raise ValueError(key)
    # Imperial wraps the family figure on reduced plans across columns.
    first = raw.split("\f")[0]
    if not kp:
        first = " ".join(line[28:62] for line in first.splitlines())
    pairs = re.findall(
        r"\$([\d,]+) (?:Individual /|per person [|])\s+\$([\d,]+) (?:Family|per)", first
    )
    ded, limit = [[int(v.replace(",", "")) for v in pair] for pair in pairs]
    if any(b != 2 * a for a, b in [ded, limit]):
        raise ValueError(key)
    return url, {
        "ded": ded[:1],
        "max": limit[:1],
        "family": {"ded": [ded], "max": [limit]},
        "examples": examples(text),
        **schedule(path, kp, reduced),
    }


def attach(cache, p):
    pid = p["id"]
    kp = pid.startswith("41094NV")
    url, base = read(cache, pid + "-01", p["name"])
    if base["ded"] != p["ded"]:
        raise ValueError(pid)
    p.update(base, type="HMO", referral="Yes, with some exceptions" if kp else "Yes")
    p["links"]["Plan contract" if pid + "-01" == EOC else "Summary of benefits"] = url
    if kp:
        p["links"]["Drug list"] = "https://www.kp.org/formulary"
    if p["metal"] == "Silver":
        p.pop("unverifiedCSR", None)
        p["variants"] = {}
        for suffix in ["04", "05", "06"]:
            link, variant = read(cache, pid + "-" + suffix, p["name"])
            p["variants"][suffix] = {
                **variant,
                "summary": link,
                "hsa": False,
                "virtualCare": {},
            }

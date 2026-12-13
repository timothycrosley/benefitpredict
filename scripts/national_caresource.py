"""Reviewed Nevada marketplace summaries, including Silver reductions."""

import hashlib
import itertools
import json
import re
import subprocess
from pathlib import Path

import pdfplumber

if __package__:
    from .national_sbc import examples, fetch
else:
    from national_sbc import examples, fetch

DOCUMENTS = json.loads(Path(__file__).with_suffix(".json").read_text())
ROOT = "https://www.caresource.com/documents/"


def extract(page):
    # Use the horizontal borders of the in-network column on the landscape SBC.
    words = page.extract_words()
    cuts = sorted(
        {
            round(x["top"])
            for x in page.edges
            if x["orientation"] == "h"
            and x["x0"] < 307
            and x["x1"] > 421
            and 63 < x["top"] < 549
        }
    )

    def cell(left, right, a, b):
        return " ".join(
            w["text"]
            for w in words
            if a < (w["top"] + w["bottom"]) / 2 < b
            and left < (w["x0"] + w["x1"]) / 2 < right
        )

    for a, b in itertools.pairwise(cuts):
        if b - a > 6:
            yield cell(160, 305, a, b), cell(305, 423, a, b)


def charge(raw):
    text = raw.replace("Coins urance", "Coinsurance").replace("Copa y", "Copay")
    m = re.fullmatch(
        r"(?:Up to )?(?:(\$[0-9]+) Copay(?: Per (?:Test|Service|Stay))?|(\d+%) Coinsurance)( after deductible)?",
        text,
    )
    if not m:
        raise ValueError(text)
    value = m[1] or m[2]
    return ("No Charge" if value == "$0" else value) + (m[3] or "")


def benefits(rows):
    if len(rows) == 38 and rows[11][0] == "":
        # A small number of summaries put a border inside the specialty charge.
        rows[11:13] = [(rows[12][0], rows[11][1] + " " + rows[12][1])]
    if len(rows) != 37:
        raise ValueError(rows)
    services = {}
    for i, start, label in [
        (0, "Teladoc", "Teladoc Health"),
        (1, "Primary care", "Primary care"),
        (2, "Specialist", "Specialist"),
        (3, "Preventive care", "Eligible preventive care"),
        (4, "Diagnostic test", "X-rays"),
        (5, "work)", "Lab tests"),
        (6, "Imaging", "Imaging"),
        (7, "Preventive", "Preventive drugs"),
        (8, "Preferred generic", "Preferred generic drugs"),
        (9, "Preferred brand", "Preferred brand drugs"),
        (10, "Non-preferred generic", "Non-preferred generic and brand drugs"),
        (11, "Preferred specialty", "Preferred specialty drugs"),
        (12, "Non-preferred specialty", "Non-preferred specialty drugs"),
        (13, "Facility fee (e.g., ambulatory", "Outpatient facility fee"),
        (14, "Physician/surgeon", "Outpatient surgery professional fee"),
        (15, "Emergency room", "Emergency room"),
        (16, "Emergency medical", "Emergency ambulance"),
        (17, "Urgent care", "Urgent care"),
        (18, "Facility fee (e.g., hospital", "Inpatient hospital stay"),
        (19, "Physician/surgeon", "Inpatient physician and surgery fees"),
        (20, "Outpatient services", "Outpatient mental health"),
        (35, "Durable medical", "Durable medical equipment"),
    ]:
        name, raw = rows[i]
        if not name.startswith(start):
            raise ValueError(name)
        if i == 15:
            raw, doctor = raw.removeprefix("Facility: ").split(" Physician: ")
            if raw != doctor:
                raise ValueError(doctor)
        if i == 20:
            raw = raw.replace("fo r", "for").split(" for office visits ")[0]
        services[label] = charge(raw.removeprefix("X-ray: ").removeprefix("Lab: "))
    return services


def read(cache, key):
    file, digest = DOCUMENTS[key]
    path = fetch(cache / file, ROOT + file)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Review Nevada summary " + key)
    text = " ".join(
        subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True).split()
    )
    if not all(
        s in text
        for s in [
            key,
            "01/01/2027",
            "12/31/2027",
            "Plan Type: HMO",
            "You can see the specialist you choose",
            "own individual deductible",
            "Insulin cost share not to exceed $35",
        ]
    ):
        raise ValueError(key)
    ded, limit = [
        [int(x.replace(",", "")) for x in pair]
        for pair in re.findall(r"\$([\d,]+) individual/\$([\d,]+) family", text[:4000])
    ]
    with pdfplumber.open(path) as pdf:
        costs = benefits([r for page in pdf.pages[1:4] for r in extract(page)])
    return {
        "summary": ROOT + file,
        "benefits": costs,
        "ded": [ded[0]],
        "max": [limit[0]],
        "family": {"ded": [ded], "max": [limit]},
        "examples": examples(text),
    }


def attach(cache, plan):
    pid = plan["id"]
    base = read(cache, pid + "01")
    if plan["ded"] != base["ded"]:
        raise ValueError(pid)
    plan["links"]["Summary of benefits"] = base.pop("summary")
    plan.update(base, type="HMO", referral="No")
    if plan["metal"] == "Silver":
        plan["variants"] = {
            suffix: read(cache, pid + suffix) for suffix in ("04", "05", "06")
        }
        plan.pop("unverifiedCSR", None)

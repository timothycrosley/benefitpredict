"""Validate and apply reviewed UHC 2027 benefit summaries to local catalogs."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pdfplumber

if __package__:
    from .national import SITE, save
    from .national_sbc import examples
    from .national_uhc_rx import DOCUMENTS
else:
    from national import SITE, save
    from national_sbc import examples
    from national_uhc_rx import DOCUMENTS

HASHES = json.loads(Path(__file__).with_suffix(".json").read_text())
BASE = "https://www.uhc.com/ifp/sbc."


def fee(raw, ded):
    if raw == "No Charge":
        return raw
    amount = re.fullmatch(
        r"(?:\$([\d,]+) copay /(?:visit|service|date of service|prescription)|(\d+)% coinsurance)(, deductible does not apply)?",
        raw,
    )
    if not amount:
        raise ValueError(raw)
    charge = "$" + amount[1].replace(",", "") if amount[1] else amount[2] + "%"
    if charge in ("0%", "$0"):
        charge = "No Charge"
    return charge + (" after deductible" if ded and not amount[3] else "")


def pairs(text):
    return [
        [int(a.replace(",", "")), int(b.replace(",", ""))]
        for a, b in re.findall(r"\$([\d,]+) Individual / \$([\d,]+) Family", text)
    ]


def schedule(tables, ny):
    first = tables[0]
    ded = pairs(first[1][1]) + pairs(first[3][1])
    limit = pairs(first[4][1])
    if len(ded) != (1 if first[3][1] == "No." else 2) or len(limit) != (
        2 if "Network Medical:" in first[4][1] else 1
    ):
        raise ValueError(first[:5])
    cells = {}
    last = None
    if first[-1][1] == "Primary care visit to":
        cells["Primary care visit"] = first[-1][2] + " " + tables[1][2][2]
    surgery = {}
    for page in tables[1:5]:
        for row in page:
            if len(row) != 5:
                continue
            name, charge = row[1:3]
            # The outpatient rows precede the inpatient fees with similar names.
            for prefix, label in [
                ("Facility fee", "Outpatient facility fee"),
                ("Physician/surgeon", "Outpatient surgery professional fee"),
            ]:
                if name.startswith(prefix):
                    surgery.setdefault(label, charge)
            if not name and charge == "deductible does not apply":
                if last is None or not cells[last].endswith(","):
                    raise ValueError(last)
                cells[last] += " " + charge
            if name and name != "Services You May Need":
                cells[name] = charge
                last = name

    def lookup(start):
        (result,) = [v for k, v in cells.items() if k.startswith(start)]
        return result

    svc = {}

    def medical(label, raw):
        office, sep, hospital = raw.partition(" Hospital: ")
        if sep:
            if not office.startswith("Free Standing/Office: "):
                raise ValueError(raw)
            svc[label + " (hospital)"] = fee(hospital, ded[0][0])
            office = office.removeprefix("Free Standing/Office: ")
        svc[label] = fee(office, ded[0][0])

    if len(surgery) != 2:
        raise ValueError(surgery)
    for label, raw in surgery.items():
        medical(label, raw)
    for start, label in [
        ("Primary care visit", "Primary care"),
        ("Specialist visit", "Specialist"),
        ("Preventive care", "Eligible preventive care"),
        ("Emergency room care", "Emergency room"),
        ("Urgent care", "Urgent care"),
        ("Imaging (", "Imaging"),
        ("Outpatient services", "Outpatient mental health"),
        ("Durable medical", "Durable medical equipment"),
    ]:
        charge = (
            lookup(start)
            .removeprefix("Office Visit: ")
            .split(" Intensive Outpatient:")[0]
        )
        if ny:
            charge = re.split(r"Visits [24]\+: ", charge)[-1]
        medical(label, charge)
    tests = lookup("Diagnostic test")
    lab, xray = (
        tests.removeprefix("Lab Testing: ").split(" X-Ray/Diagnostics: ")
        if "Lab Testing:" in tests
        else (tests, tests)
    )
    medical("Lab tests", lab)
    medical("X-rays", xray)
    for i in range(1, 4 if ny else 6):
        svc[f"Tier {i} drugs"] = fee(lookup(f"Tier {i} "), ded[-1][0])
    return {
        "ded": [pair[0] for pair in ded],
        "max": [pair[0] for pair in limit],
        "family": {"ded": ded, "max": limit},
        "benefits": svc,
    }


def read(cache, key):
    path = cache / (key + ".pdf")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[key]:
        raise ValueError("Review updated UHC summary " + key)
    text = " ".join(
        subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True).split()
    )
    if "01/01/2027 - 12/31/2027" not in text or ("MD" in key and key not in text):
        raise ValueError(key)
    if not re.search(
        r"Do you need a referral (?:to )?(?:see a specialist[?] )?Yes[.]", text
    ):
        raise ValueError(key)
    with pdfplumber.open(path) as pdf:
        tables = [
            [
                [" ".join((v or "").split()) for v in row]
                for table in page.extract_tables()
                for row in table
            ]
            for page in pdf.pages[:5]
        ]
    data = schedule(tables, "NY" in key)
    data.update(examples=examples(text), summary=BASE + key + ".en.2027.pdf")
    return data


def build(cache, root=SITE):
    cache.mkdir(parents=True, exist_ok=True)
    if any(not (cache / (key + ".pdf")).exists() for key in HASHES):
        subprocess.run(
            [
                "node",
                Path(__file__).with_name("national_uhc.cjs"),
                "--summaries",
                cache,
            ],
            check=True,
        )
    schedules = {key: read(cache, key) for key in HASHES}
    catalogs = {}
    seen = set()
    for state in ["MD", "NY"]:
        for path in (root / "data" / (state + "27")).glob("*.json"):
            data = json.loads(path.read_bytes())
            for p in data["plans"]:
                if p["issuer"] != "UnitedHealthcare":
                    continue
                key = p["id"] + "-01"
                seen.add(key)
                base = schedules[key]
                if data["year"] != 2027:
                    raise ValueError(key)
                p["links"]["Summary of benefits"] = base["summary"]
                p["links"]["Drug list"] = DOCUMENTS[state][3]
                p["referral"] = "Yes"
                p["examples"] = base["examples"]
                for field in ("ded", "max", "family"):
                    p[field] = base[field]
                if not p.get("nyStandard"):
                    p["benefits"].update(base["benefits"])
                else:
                    p["benefits"].update(
                        {
                            k: v
                            for k, v in base["benefits"].items()
                            if k.endswith(" drugs") or k not in p["benefits"]
                        }
                    )
                if state == "MD" and p["metal"] == "Silver":
                    p.pop("unverifiedCSR", None)
                    p.setdefault("variants", {})
                    for suffix in ("04", "05", "06"):
                        vk = p["id"] + "-" + suffix
                        old = p["variants"].get(suffix, {})
                        p["variants"][suffix] = {
                            **old,
                            **schedules[vk],
                            "benefits": {
                                **old.get("benefits", {}),
                                **schedules[vk]["benefits"],
                            },
                            "hsa": False,
                        }
                        seen.add(vk)
            catalogs[path] = data
    if seen != set(HASHES):
        raise ValueError("Review UHC plan set")
    for path, data in catalogs.items():
        save(path, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    build(parser.parse_args().cache)

"""Jefferson Health Plans 2027 Pennsylvania on-exchange SBC schedules."""

import csv
import hashlib
import re
import subprocess
from pathlib import Path

if __package__:
    from .national_sbc import examples, fetch
else:
    from national_sbc import examples, fetch

DIRECTORY = "https://www.jeffersonhealthplans.com/individuals-families/for-members/member-resources/summary-of-benefits/"
BASE = "https://www.jeffersonhealthplans.com/content/dam/jeffersonhealthplans/documents/sbc/2027/jefferson-health-plans-"
VERSIONS = {"01": "on-exchange", "04": "73", "05": "87", "06": "94"}
SOURCE = Path(__file__).with_suffix(".csv")


def schedules():
    rows = list(csv.DictReader(SOURCE.read_text().splitlines()))
    mapping = {r["schedule"]: r for r in rows}
    if len(mapping) != 28 or len(rows) != 28:
        raise ValueError("Review Jefferson plan roster")
    return mapping


def thresholds(path, hmo):
    # Page one lists medical tiers, any separate prescription deductible,
    # then the spending limit. Ignore Tier 2 and out-of-network amounts.
    raw = subprocess.check_output(
        [
            "pdftotext",
            "-layout",
            "-f",
            "1",
            "-l",
            "1",
            "-x",
            "171",
            "-y",
            "170",
            "-W",
            "159",
            "-H",
            "384",
            path,
            "-",
        ],
        text=True,
    )
    # Total Silver HMO 73 omits the dollar sign on the family deductible.
    column = " ".join(raw.split()).replace("/ 11,000 Family", "/ $11,000 Family")
    amounts = [int(v.replace(",", "")) for v in re.findall(r"\$([\d,]+)", column)]
    if not hmo:
        amounts = amounts[:-2]
    if len(amounts) not in (6, 8):
        raise ValueError(path)
    ded = [amounts[:2]]
    if len(amounts) == 8:
        ded.append(amounts[4:6])
    cap = amounts[-2:]
    if not all(a * 2 == b for a, b in [*ded, cap]) or not 0 < cap[0] <= 12000:
        raise ValueError(path)
    return {
        "ded": [x[0] for x in ded],
        "max": [cap[0]],
        "family": {"ded": ded, "max": [cap]},
    }


def read(cache, row, name, suffix):
    schedule = row["schedule"]
    url = BASE + schedule + "-pa.pdf"
    path = fetch(cache / url.split("/")[-1], url)
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError("Review changed Jefferson summary " + url)
    text = " ".join(
        subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True).split()
    )
    version = "On Exchange" if suffix == "01" else VERSIONS[suffix] + "%"
    title = (name + " " + version).replace(" + ", " ")
    if (
        title not in " ".join(text[:300].replace("+", " ").split())
        or "01/01/2027" not in text[:300]
        or "12/31/2027" not in text[:300]
        or "You can see the specialist you choose without a referral" not in text
        or "designated telemedicine providers" not in text
    ):
        raise ValueError("Check Jefferson plan identity and terms " + url)
    data = thresholds(path, name.endswith("HMO"))
    b = {"Eligible preventive care": "No Charge"}
    for service, rule in row.items():
        if service in ("schedule", "sha256") or not rule:
            continue
        if not re.fullmatch(r"(No Charge|\$\d+|\d+%)( after deductible)?", rule):
            raise ValueError((schedule, service, rule))
        b[service] = rule
    data.update(benefits=b, examples=examples(text), summary=url)
    if "Rehabilitative PT and OT" in b:
        data["limits"] = {
            "Rehabilitative PT and OT": {
                "quantity": 30,
                "unit": "Visit(s) per Benefit Period",
            }
        }
    else:
        data["limits"] = {}
    return data


def attach(cache, plan, rows):
    # Some leftmost state filing columns clip the first letters of Jefferson.
    design, metal, kind = plan["name"].split(" + ")[-3:]
    if kind != plan["type"] or metal != plan["metal"]:
        raise ValueError(plan["id"])
    name = f"Jefferson Health Plans + {design} + {metal} + {kind}"
    key = f"{design}-{metal}-{kind}".lower().replace("$0 deductible", "zero-deductible")
    for suffix, version in VERSIONS.items():
        if suffix != "01" and metal != "Silver":
            continue
        data = read(cache, rows.pop(key + "-" + version), name, suffix)
        if suffix == "01":
            # The state exhibit combines medical and drug deductibles except
            # for the $0 Bronze PPO, which reports only the medical amount.
            expected = sum(data["ded"])
            if plan["id"] == "19702PA0010001":
                if data["ded"] != [0, 5000]:
                    raise ValueError(name)
                expected = 0
            if plan["ded"] != [expected] or plan["max"] != data["max"]:
                raise ValueError((name, data["ded"], plan["ded"]))
            plan["links"]["Summary of benefits"] = data.pop("summary")
            plan["links"]["Plan documents"] = DIRECTORY
            plan["links"].pop("Filed benefits", None)
            plan.update(data)
        else:
            plan.setdefault("variants", {})[suffix] = data
    plan.pop("unverifiedCSR", None)
    plan.update(
        name=name,
        referral="No",
        network="Tier 1 Enhanced" if kind == "HMO" else "In-network PPO",
    )
    plan["virtualCare"] = {
        "Primary care": "Jefferson designated telemedicine providers"
    }
    surgery = "Some outpatient surgery services require preapproval. Without it the plan may pay nothing."
    plan["summaryApprovals"] = {
        "Imaging": "Some scans may need preapproval. Check the procedure with Jefferson.",
        "Outpatient facility fee": surgery,
        "Outpatient surgery professional fee": surgery,
        "Inpatient hospital stay": "Jefferson requires preapproval for planned admissions or the plan will pay nothing.",
        "Medical equipment": "Some equipment requires preapproval. Confirm the item with Jefferson.",
    }

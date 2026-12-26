"""Replay the private Maine AI/AN zero cost-sharing issuer document audit.

PYTHONPATH=.:src python -B -m scripts.marketplace_maine_zero
No sales geography, plan availability, premiums or individual eligibility claims.
"""

import hashlib
import json
import re

from scripts.marketplace_illinois import pdf
from scripts.marketplace_maine_hphc import CACHE, ON, docs
from scripts.marketplace_maine_hphc_choice import PROOF, SHA
from scripts.national_verify import require
from scripts.wa_storage import ROOT, reservation

ZERO = ROOT / "raw/national-coverage/me2027-hphc-zero"
CHANNEL = ON + " - AI/AN - $0"
CATALOG = "74c2cb29f5edc9eb94080896699b921b2d0da3c65107385b0dfb3afb399be6aa"
PILOT = "ee5b4346a603fe28deb989dc552ef7c329b7610cf3b5117d028d9ce2b4e91916"
BATCH = "91a66cc04d9ad1bd1f8fedb388e99a0bd70450c4eec28c10875e6d81bef0974a"


def pinned(path, sha):
    data = path.read_bytes()
    require(
        not path.is_symlink() and hashlib.sha256(data).hexdigest() == sha,
        "Source drift",
    )
    return data


def parse(record, pages, parents):
    # The issuer repeats generic names across different parent plans.
    # Use the exact printed variant, never order, to identify the parent.
    first = " ".join(pages.split("\f")[0].split())
    forms = re.findall(r"Form No: (\d+) _IND_(96667ME\d{7}-02)\b", first)
    require(
        len(forms) == 1
        and re.findall(r"\d{5}[A-Z]{2}\d{7}-\d{2}", pages) == [forms[0][1]],
        "Ambiguous form",
    )
    form, variant = forms[0]
    plan = variant[:-3]
    parent = parents.get(plan + "-01", {})
    require(
        parent.get("plan") == plan and parent.get("variant") == plan + "-01",
        "Parent mismatch",
    )
    name = parent["name"]
    family = (
        "National Access"
        if "National Access" in name
        else "Maine's Choice Plus HMO"
        if "Choice Plus HMO" in name
        else "HMO"
    )
    kind = "EPO" if family == "National Access" else "HMO"
    require(
        form == ("3066" if kind == "EPO" else "3067")
        and record["channel"] == CHANNEL
        and record["name"] == family + " CSR 100"
        and kind == record["kind"]
        and f"Coverage Period: 01/01/2027 - 12/31/2027 {record['name']} Coverage for: Individual + Family | Plan Type: {kind}"
        in first,
        "Scope mismatch",
    )
    anchors = re.findall(r"(MD\d+, RX\d+, VS\d+)", first)
    require(
        anchors == [", ".join(record[k] for k in ("medical", "rx", "vision"))],
        "Product mismatch",
    )
    require(
        "What is the overall $0 See the Common Medical Events" in first
        and "deductible? Benefits are administered on a Calendar Year basis" in first
        and "What is the out-of-pocket Not applicable. This plan does not have an out-of-pocket limit on your expenses."
        in first,
        "Benefit mismatch",
    )
    return {
        **record,
        "plan": plan,
        "variant": variant,
        "form": form,
        "parent_name": name,
        "deductible_cents": 0,
        "oop_cents": None,
        "oop_status": "not_applicable",
        "effective": "2027-01-01",
        "ends": "2027-12-31",
        "page": 1,
    }


def visits(pages, kind, plus):
    first, second, *_ = pages.split("\f")
    answers = re.findall(r"Do you need a referral to\s+(No|Yes)\.", first)
    require(
        answers == ["No" if kind == "EPO" else "Yes"] and "see a specialist?" in first,
        "Specialist referral drift",
    )
    chart = " ".join(second.split())
    opening = "Primary care visit to treat an"
    require(
        chart.count(opening) == 1 and chart.count("Specialist visit") == 1,
        "Visit scope drift",
    )
    if plus:
        columns = "Preferred Provider Standard Provider"
        amount = "No charge; deductible No charge; deductible Not covered None"
        qualifier = "does not apply does not apply"
        tiers = ["preferred", "standard"]
    else:
        columns = "Network Provider Out-of-Network Provider"
        amount = "No charge; deductible does Not covered None"
        qualifier = "not apply"
        tiers = ["network"]
    require(
        columns in chart
        and f"{opening} {amount} provider’s office or clinic injury or illness {qualifier} Specialist visit {amount} {qualifier} Preventive care/screening/"
        in chart,
        "Visit terms changed",
    )
    return {
        "specialist_referral": answers[0] == "Yes",
        "tiers": tiers,
        "primary_injury_illness": "no_charge",
        "specialist": "no_charge",
        "deductible_applies": False,
        "out_of_network": "not_covered",
        "pages": [1, 2],
    }


def audit():
    catalog = pinned(CACHE / "plans.html", CATALOG).decode()
    parents = json.loads(pinned(PROOF, SHA))["variants"]
    receipts = [
        json.loads(pinned(ZERO / "pilot.json", PILOT)),
        *map(json.loads, pinned(ZERO / "batch.jsonl", BATCH).splitlines()),
    ]
    by_url = {r["url"]: r for r in receipts}
    rows = [r for r in docs(catalog) if r["channel"] == CHANNEL]
    require(
        len(by_url) == len(rows) == len(receipts) == 12
        and {r["sbc"] for r in rows} == by_url.keys(),
        "Archive mismatch",
    )
    result = {}
    for r in rows:
        section = catalog.split('id="plan-document-' + r["doc"] + '--expanded"')[
            1
        ].split("</tr>")[0]
        require(
            'href="' + r["sbc"].removeprefix("https://www.harvardpilgrim.org") + '"'
            in section,
            "Unexpected href",
        )
        for k in ("rx", "vision"):
            found = re.findall(f'class="{k}-number">([A-Z]+[0-9]+)<', section)
            require(len(found) == 1, "Missing code")
            r[k] = found[0]
        path = ZERO / (r["doc"] + ".pdf")
        rec = by_url[r["sbc"]]
        require(
            rec["status"] == 200
            and rec["reason"] is None
            and len(pinned(path, rec["sha256"])) == rec["bytes"],
            "Receipt mismatch",
        )
        pages = pdf(path)
        evidence = parse(r, pages, parents)
        evidence["office"] = visits(pages, r["kind"], "Choice Plus" in r["name"])
        key = evidence["variant"]
        require(key not in result, "Repeated sibling")
        result[key] = {**evidence, "at": rec["at"], "sha256": rec["sha256"]}
    require(
        set(result) == {k[:-3] + "-02" for k in parents if k.endswith("-01")},
        "Incomplete family",
    )
    return {
        "private": True,
        "county_credits": 0,
        "source": "https://www.harvardpilgrim.org/enroll/2027-me-individual-sob-sbc",
        "catalog_sha256": CATALOG,
        "parent_proof_sha256": SHA,
        "variants": result,
    }


if __name__ == "__main__":
    with reservation(0):
        print(json.dumps(audit(), indent=2))

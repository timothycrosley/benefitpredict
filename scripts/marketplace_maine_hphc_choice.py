"""Private Maine Choice Plus exchange SBC terms without sales or price claims."""

import json
import re
from pathlib import Path

import pdfplumber

from scripts.marketplace_anthem_sbc import normalized
from scripts.marketplace_maine import INPUTS, STANDARD
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PROOF = (
    ROOT
    / "reports/national-coordination/discovery/me-hphc-enrollment-v1-nwlz7o_0/enrollment.json"
)
SHA = "52809fc742df324edce7cc278cddcdf3cf32fa27845c44f25f2ec013a30c9c74"
BASE = ROOT / "raw/national-coverage/me2027-hphc-base"
VARIANTS = {f"96667ME0310{suffix}-01" for suffix in ("173", "175", "177", "181")}
PAIR = r"\$([\d,]+) member/ \$([\d,]+) family"


def tiers(deductible, limit):
    def parse(text, label):
        match = re.fullmatch(
            f"Preferred {label}: {PAIR} Standard {label}: {PAIR}", text
        )
        require(match, "Expected both preferred and standard " + label)
        member, family, other, household = [
            int(x.replace(",", "")) * 100 for x in match.groups()
        ]
        require(
            member > 0
            and other > 0
            and family == 2 * member
            and household == 2 * other,
            "Member/family limits",
        )
        return [[member, family], [other, household]]

    ded = parse(
        deductible.removeprefix(
            "Medical & Prescription Drug Deductible: "
        ).removesuffix(" Benefits are administered on a Calendar Year basis"),
        "Deductible",
    )
    oop = parse(limit, "Network")
    require(
        all(a[0] <= b[0] for a, b in zip(ded, oop, strict=True)),
        "Deductible exceeds out-of-pocket limit",
    )
    return {
        key: {"deductible_cents": d, "oop_cents": o}
        for key, d, o in zip(("preferred", "standard"), ded, oop, strict=True)
    }


def extract(key, record, standard):
    source = record["sbc"]
    path = Path(source["path"])
    require(
        key in VARIANTS
        and record["variant"] == key
        and record["plan"] == key[:-3]
        and standard["plus"]
        and standard["variant"] == "standard"
        and standard["source"] == source["url"]
        and record["name"] == standard["name"]
        and path.parent == BASE
        and hashfile(path) == source["sha256"],
        "Maine SBC changed",
    )
    with pdfplumber.open(path) as pdf:
        first, second = pdf.pages[:2]
        text = normalized(first.extract_text())
        require(
            record["name"] in text
            and "Coverage Period: 01/01/2027 - 12/31/2027" in text
            and re.findall(r"Form No: 3067 _IND_(\w+-\d+)", text) == [key]
            and f"pdid={record['pd']}&year=2027" in text
            and ", ".join(record[k] for k in ("medical", "rx", "vision")) in text,
            "Wrong Choice Plus footer",
        )
        questions = {}
        for row in first.extract_tables()[0][2:7]:
            question, answer, context = [normalized(c) for c in row if normalized(c)]
            questions[question] = (answer, context)
        referral, basis, office = second.extract_tables()
    ded, family_rule = questions["What is the overall deductible?"]
    before, exception = questions[
        "Are there services covered before you meet your deductible?"
    ]
    other = questions["Are there other deductibles for specific services?"][0]
    limit, limit_rule = questions["What is the out-of-pocket limit for this plan?"]
    excluded = questions["What is not included in the out-of-pocket limit?"][0]
    both = tiers(ded, limit)
    require(
        other == "No."
        and "Calendar Year" in ded
        and "copayment or coinsurance may apply" in exception
        and both["preferred"]["deductible_cents"]
        == [v * 100 for v in standard["family"]["ded"][0]]
        and both["preferred"]["oop_cents"]
        == [v * 100 for v in standard["family"]["max"][0]],
        "Preferred design mismatch",
    )
    require(
        [normalized(c) for c in referral[-1][:2]]
        == ["Do you need a referral to see a specialist?", "Yes."]
        and [normalized(c) for c in office[2][2:4]]
        == ["Preferred Provider", "Standard Provider"]
        and normalized(office[3][1]).startswith("Primary care visit")
        and normalized(office[3][-1])
        == "No cost sharing using Virtual-Only provider No copay for the first office visit/member"
        and normalized(office[4][1]) == "Specialist visit",
        "Choice Plus conditions changed",
    )
    return {
        "plan": record["plan"],
        "variant": key,
        "name": record["name"],
        "year": 2027,
        "source": source["url"],
        "source_sha": source["sha256"],
        "pages": [1, 2],
        "tiers": both,
        "amount_order": ["member", "family"],
        "period": "calendar year",
        "deductible_rule": family_rule,
        "before_deductible": before.replace("Non- hospital", "Non-hospital"),
        "cost_sharing": normalized(basis[0][1]),
        "copay_or_coinsurance_may_apply": True,
        "other_deductibles": other,
        "oop_rule": limit_rule,
        "oop_exclusions": excluded.replace("balance- billing", "balance-billing"),
        "primary_conditions": normalized(office[3][-1]),
        "specialist_referral_required": True,
        "scope": "Standard exchange variant only. Confirm provider tier separately. No county sales, premium or price evidence.",
    }


def review():
    require(
        hashfile(PROOF) == SHA and hashfile(STANDARD) == INPUTS[STANDARD],
        "HPHC proof changed",
    )
    proof = json.loads(PROOF.read_bytes())
    manifest = BASE / "attempts.jsonl"
    require(
        hashfile(manifest) == proof["sha256"][str(manifest)],
        "HPHC receipt ledger changed",
    )
    receipts = {
        r["file"]: r for r in map(json.loads, manifest.read_text().splitlines())
    }
    records = [
        r
        for r in json.loads(STANDARD.read_bytes())["harvard"]
        if r["plus"] and r["variant"] == "standard"
    ]
    lookup = {r["source"]: r for r in records}
    require(len(records) == len(lookup) == 4, "Choice Plus plan count")
    result = {}
    for key in sorted(VARIANTS):
        record = proof["variants"][key]
        source = record["sbc"]
        receipt = receipts[Path(source["path"]).name]
        require(
            receipt["status"] == 200
            and receipt["final"] == receipt["url"] == source["url"]
            and receipt["sha256"] == source["sha256"],
            "SBC receipt mismatch",
        )
        result[key] = extract(key, record, lookup[source["url"]])
    require(
        {r["source"] for r in result.values()} == lookup.keys(),
        "Missing Choice Plus sources",
    )
    return result

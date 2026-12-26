"""Virginia Kaiser issuer SBCs and separate, unverified UHC resource links."""

import json
import re
from collections import defaultdict

import duckdb

from scripts.marketplace_anthem_sbc import BASE, BASE_SHA, merge
from scripts.marketplace_supply import attempts
from scripts.marketplace_va_remaining import RAW
from scripts.marketplace_va_remaining import review as geography
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

FOLDER = ROOT / "staging/national-coverage/va2027-kicuioo2"
PIN = "bc92fa16d37e85b592c2d7517b6cfaafc96243ae0ba3b4556823c3bcb0666a17"
RECEIPTS = RAW / "va-uhc-0tej3xpk/requests.jsonl"
ATTEMPTS_SHA = "8174a81cae71c414e09d52eae334d7185f6f55d7b2ef05e456a93408079f3852"


def check_office(terms, copay, coinsurance):
    # Compare amounts only. Visit limits and deductible exceptions stay in the SBC.
    if copay == "No Charge after deductible":
        require(
            terms.lower().endswith(("no charge", "no charge / visit"))
            and "$" not in terms,
            "Kaiser office cost",
        )
    elif copay != "Not Applicable":
        require(
            re.findall(r"\$(\d+) / visit", terms) == [copay.split()[0]],
            "Kaiser office copay",
        )
    rates = re.findall(r"(\d+)% coinsurance", terms)
    require(
        rates == ([] if coinsurance == "Not Applicable" else [coinsurance.split()[0]]),
        "Kaiser office coinsurance",
    )


def design(pid, r, doc, b, counties):
    require(
        r["issuer_source"] == {"url": doc["source"], "sha256": doc["sha256"]}
        and b["sbc_url"] == doc["source"]
        and doc["variant"] == "01"
        and len(doc["benefits"]) == 29,
        "Kaiser base variant",
    )
    ded = [n * 100 for n in doc["ded"]]
    oop = [n * 100 for n in doc["max"]]
    rx = doc["other_deductibles"] != "No."
    require(
        b["integrated_oop"] == "Yes"
        and b["multi_tier"] == "No"
        and b["integrated_ded"] == ("No" if rx else "Yes"),
        "Kaiser deductible scope",
    )
    for key, pair in (("medical_ded" if rx else "ded", ded), ("oop", oop)):
        require(
            pair
            == [b[key + "_" + scope + "_cents"] for scope in ("individual", "family")],
            "Kaiser limit disagreement",
        )
    if rx:
        require(
            "$500 Individual in network." in doc["other_deductibles"]
            and b["drug_ded_individual_cents"] == 50000
            and b["drug_ded_family_cents"] is None,
            "Kaiser drug exception",
        )
    for office in ("primary", "specialist"):
        check_office(
            doc["benefits"][office]["in_network"],
            b[office + "_copay"],
            b[office + "_coinsurance"],
        )
    return {
        "plan": pid,
        "name": r["name"],
        "contract": pid + "-01",
        "source": doc["source"],
        "source_sha": doc["sha256"],
        "network": r["network"],
        "counties": sorted(counties),
        "scope": "Kaiser VA issuer SBC, standard exchange version only. Check plan eligibility, including catastrophic eligibility, and all conditional visit limits.",
        "benefits": {
            "deductible_cents": ded,
            "oop_cents": oop,
            "separate_drug_deductible_cents": [50000, None] if rx else None,
            "drug_limitations": doc["other_deductibles"],
            "referral": doc["referral"],
            "cost_basis": doc["cost_basis"],
            "services": doc["benefits"],
        },
    }


def review():
    path = FOLDER / "benefits.json"
    require(
        hashfile(path) == PIN
        and hashfile(BASE) == BASE_SHA
        and hashfile(RECEIPTS) == ATTEMPTS_SHA,
        "Virginia design inputs changed",
    )
    docs = json.loads(path.read_bytes())
    targets = {}
    counties = defaultdict(set)
    for (pid, c), r in geography(FOLDER).items():
        if pid.startswith(("95185VA", "24251VA")):
            targets[pid] = r
            counties[pid].add(c)
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        rows = d.execute(
            "select to_json(b) from read_parquet(?) b where state='VA' and plan_id in (from unnest(?)) and effective='2027-01-01' and expires='2027-12-31' and published='Yes'",
            [str(BASE), list(targets)],
        ).fetchall()
    require(len(rows) == len(targets) == 32, "Kaiser and UHC controls")
    confirmed, held = {}, {}
    for (row,) in rows:
        b = json.loads(row)
        pid = b["plan_id"]
        r = targets[pid]
        require(r["network"] == b["network_id"], "Virginia network drift")
        if pid.startswith("95185VA"):
            require(len(counties[pid]) == 18, "Kaiser geography")
            confirmed[pid] = design(pid, r, docs[pid], b, counties[pid])
        else:
            require(
                len(counties[pid]) == 44
                and r["summary_link"]
                == "https://www.uhcexchange.com/ifp/sbc." + pid + "-01.en.2027.pdf"
                and b["sbc_url"].endswith(pid + "-00.en.2027.pdf"),
                "UHC variant mismatch",
            )
            held[pid] = r["summary_link"]
    require(len(confirmed) == 12 and len(held) == 20, "Virginia base count")
    return confirmed, held


def apply(db):
    if not db.execute("select 1 from imported where name='va_remaining'").fetchone():
        return
    confirmed, held = review()
    merge(db, confirmed, "VA", "va_kaiser_benefits", PIN)
    with db:
        attempts(
            db, "va_uhc_sbc", list(map(json.loads, RECEIPTS.read_text().splitlines()))
        )
        for pid, url in held.items():
            if not db.execute(
                "select 1 from official_resource where plan=? and url=?", (pid, url)
            ).fetchone():
                db.execute(
                    "insert into official_resource values(?,'SBC',?,?,'issuer link only, document unverified')",
                    (pid, pid + "-01", url),
                )

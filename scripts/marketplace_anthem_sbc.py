"""Check Anthem public on-exchange contracts against preliminary CMS base designs."""

import json
import re

import duckdb
import pdfplumber

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

BASE = ROOT / "staging/national-coverage/rbis-benefits-x4mn7_zp/base.parquet"
BASE_SHA = "1d7fdc8418f72bf2d4937045ad5843b5610c173d45a711a622e14a35b42ad812"
SITE = "https://www.sbc.anthem.com/dps/"
SERVICES = {
    "Primary care visit": "primary",
    "Specialist visit": "specialist",
    "Preventive care": "preventive",
    "Diagnostic test": "diagnostic",
    "Imaging (": "imaging",
    "Emergency room care": "emergency",
    "Urgent care": "urgent",
    "Facility fee (e.g., hospital": "hospital",
    "Facility fee (e.g., ambulatory": "ambulatory",
    "Generic drugs (Tier 1)": "generic",
    "Preferred brand drugs": "preferred_brand",
    "Non-preferred brand drugs": "nonpreferred_brand",
    "Specialty drugs (Tier 4)": "preferred_specialty",
    "Typically Generic": "generic",
    "Typically Preferred Brand": "preferred_brand",
    "Typically Non-Preferred Brand": "nonpreferred_brand",
    "Typically Preferred Specialt": "preferred_specialty",
}


def normalized(s):
    return " ".join((s or "").split())


def limits(answer):
    pair = re.search(r"\$([\d,]+)/person or \$([\d,]+)/family", answer)
    require(pair and "In-Network" in answer, "Anthem limit format " + answer)
    return [int(x.replace(",", "")) * 100 for x in pair.groups()]


def check_office(terms, copay, coinsurance):
    if copay.isdigit():
        if coinsurance == "No Charge after deductible":
            require(
                terms
                == "$"
                + copay
                + "/visit for the first 3 visits; deductible does not apply, then 0% coinsurance",
                "Anthem capped copay",
            )
        else:
            require(
                coinsurance == "Not Applicable"
                and terms == "$" + copay + "/visit, deductible does not apply",
                "Anthem office copay " + terms,
            )
    elif copay == "No Charge after deductible":
        require(
            coinsurance == "Not Applicable" and terms == "0% coinsurance",
            "Anthem office deductible",
        )
    else:
        require(
            copay == "Not Applicable"
            and re.fullmatch(r"\d+% coinsurance", terms)
            and coinsurance
            == terms.replace("% coinsurance", " Coinsurance after deductible"),
            "Anthem office coinsurance " + terms,
        )


def extract(path, code, name, base):
    services = {}
    tiered = base["multi_tier"] == "Yes"
    with pdfplumber.open(path, pages=[1, 2, 3]) as pdf:
        page = pdf.pages[0]
        body = normalized(page.extract_text())
        require(
            "01/01/2027 - 12/31/2027" in body
            and "Plan Type: HMO" in body
            and name in body
            and base["plan_id"][5:7] + "/IND/" in body
            and "/" + code + "/01-27" in body
            and "https://eoc.anthem.com/eocdps/" + code + "IND01012027" in body,
            "Anthem document identity " + code,
        )
        answers = {
            normalized(row[0]): normalized(row[1])
            for row in max(page.extract_tables(), key=len)
            if row[0] and row[1]
        }
        for pg in pdf.pages[1:]:
            table = max(pg.extract_tables(), key=len)
            cols = [normalized(x) for x in table[1][2:-1]]
            expected = ["In-Network Provider", "Out-of-Network Provider"]
            if tiered:
                expected.insert(0, "Preferred Network Provider")
            require(
                len(cols) == len(expected)
                and all(
                    col.startswith(name)
                    for col, name in zip(cols, expected, strict=True)
                ),
                "Anthem tier ordering",
            )
            for row in table[2:]:
                for prefix, k in SERVICES.items():
                    if not normalized(row[1]).startswith(prefix):
                        continue
                    require(
                        k not in services
                        and len(row) == 5 + int(tiered)
                        and row[-3]
                        and (not tiered or row[2]),
                        "Ambiguous Anthem service " + k,
                    )
                    services[k] = {
                        "page": pg.page_number,
                        "in_network": normalized(row[-3]),
                        "out_of_network": normalized(row[-2]),
                        "limitations": normalized(row[-1]),
                    }
                    if tiered:
                        services[k]["preferred_network"] = normalized(row[2])
    ded = limits(answers["What is the overall deductible?"])
    oop = limits(
        next(v for q, v in answers.items() if q.startswith("What is the out-of-"))
    )
    extra = answers["Are there other deductibles for specific services?"]
    rx = None if extra == "No." else limits(extra)
    require(
        base["integrated_oop"] == "Yes"
        and base["multi_tier"] in {"Yes", "No"}
        and (base["integrated_ded"] == "Yes") == (rx is None),
        "Anthem integration mismatch",
    )
    for key, pair in (
        ("ded" if rx is None else "medical_ded", ded),
        ("oop", oop),
        ("drug_ded", rx or [None, None]),
    ):
        require(
            pair
            == [base[key + "_" + kind + "_cents"] for kind in ("individual", "family")],
            "Anthem limit disagreement " + key,
        )
    for office in ("primary", "specialist"):
        require(
            not tiered or services[office]["preferred_network"] == "Not Applicable",
            "Unexpected preferred office tier",
        )
        terms = services[office]["in_network"]
        if base["plan_id"] == "88380VA0990043" and office == "primary":
            prefix = "No charge for the first 5 visits; then "
            require(
                code == "0DP9"
                and terms.startswith(prefix)
                and "All office visit copayments count towards the same 5 visit limit."
                in services[office]["limitations"],
                "Virginia shared office limit",
            )
            terms = terms.removeprefix(prefix)
        check_office(
            terms,
            base[office + "_copay"],
            base[office + "_coinsurance"],
        )
    require(
        set(services) == set(SERVICES.values()), "Anthem incomplete service set " + code
    )
    return {
        "deductible_cents": ded,
        "oop_cents": oop,
        "separate_drug_deductible_cents": rx,
        "before_deductible": next(
            v for q, v in answers.items() if q.startswith("Are there services")
        ),
        "services": services,
    }


def match(row, contract, title, state, network):
    return (
        row["state"] == state
        and row["contractCode"] == contract
        and row["excngPlnId"] == "On"
        and row["marketUnit"] == "Individual"
        and row["language"] == "English"
        and row["docType"] == "SBC"
        and row["planName"] == title
        and row["planType"] == "HMO"
        and row["coveragePeriod"] == "01/01/2027 - 12/31/2027"
        and row["networkID"] == network
        and row["planStatus"] == "New/Renew"
    )


def review(targets, raw, index, log, state, network):
    receipts_path = raw / "requests.jsonl"
    require(
        hashfile(receipts_path) == log and hashfile(BASE) == BASE_SHA,
        "Anthem input drift",
    )
    receipts = {
        r["file"]: r
        for r in map(json.loads, receipts_path.read_text().splitlines())
        if r["status"] == 200
    }
    index_sha = hashfile(index)
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        rows = db.execute(
            "select to_json(b) from read_parquet(?) b where state=? and plan_id in (from unnest(?)) and published='Yes' and effective='2027-01-01' and expires='2027-12-31'",
            [str(BASE), state, list(targets)],
        ).fetchall()
        bases = {b["plan_id"]: b for b in (json.loads(row[0]) for row in rows)}
    records = {}
    for plan in json.loads(index.read_bytes()):
        pid = plan["plan_id"]
        if pid not in targets or 2027 not in plan["years"]:
            continue
        title = targets[pid]["name"]
        base = bases[pid]
        require(
            pid not in records
            and plan["marketing_name"] == title
            and plan["plan_id_type"] == "HIOS-PLAN-ID"
            and (state != "KY" or base["multi_tier"] == "No")
            and base["network_id"] == targets[pid]["network"],
            "Anthem roster",
        )
        m = re.fullmatch(
            r"http://www\.sbc\.anthem\.com/dps/ccd([A-Z0-9]{4})", plan["summary_url"]
        )
        require(m, "Anthem issuer contract link")
        code = m[1]
        search = code + ".json"
        filename = code + ".pdf"
        for file in (search, filename):
            require(
                hashfile(raw / file) == receipts[file]["sha256"], "Anthem issuer digest"
            )
        (result,) = [
            r
            for r in json.loads((raw / search).read_bytes())["data"]
            if match(r, code, title, state, network)
        ]
        post = receipts[filename]["post"]
        require(
            receipts[search]["post"]["contractCode"] == code
            and all(
                post[k] == result[k]
                for k in ("sbcId", "docSysId", "planName", "contractCode", "language")
            )
            and post["exchangeIndicator"] == "On",
            "Anthem form mismatch",
        )
        terms = extract(raw / filename, code, title, base)
        records[pid] = {
            "plan": pid,
            "name": title,
            "contract": code,
            "counties": targets[pid]["counties"].split(),
            "source": SITE + "ccd" + code,
            "source_sha": receipts[filename]["sha256"],
            "retrieved": receipts[filename]["at"],
            "issuer_index_sha": index_sha,
            "issuer_search_sha": receipts[search]["sha256"],
            "network": base["network_id"],
            "scope": "Issuer on-exchange base design only. Separate eligibility and reduced cost-sharing variants. CMS summary URL not used.",
            "benefits": terms,
        }
    require(
        records.keys() == targets.keys()
        and len(records)
        == len({r["contract"] for r in records.values()})
        == len(targets),
        "Anthem incomplete contract set",
    )
    return records


def merge(db, records, state, key, log):
    with db:
        for pid, r in records.items():
            match_rows = db.execute(
                "select county,name,standard_benefits from official_supply where plan=? and state=?",
                (pid, state),
            ).fetchall()
            expected = set(r["counties"])
            require(
                {c for c, _, _ in match_rows} == expected
                and all(n == r["name"] for c, n, b in match_rows),
                "Anthem supply mismatch " + pid,
            )
            body = json.dumps(r, sort_keys=True)
            existing = db.execute(
                "select terms from official_benefit where plan=?", (pid,)
            ).fetchone()
            require(
                (not existing or existing == (body,))
                and all(b == int(bool(existing)) for c, n, b in match_rows),
                "Anthem design collision",
            )
            if not existing:
                db.execute("insert into official_benefit values(?,?)", (pid, body))
                db.execute(
                    "update official_supply set standard_benefits=1 where state=? and plan=?",
                    (state, pid),
                )
            url = r["source"]
            # The contract locator identifies the issuer's SBC. No synthetic variant ID.
            if not db.execute(
                "select 1 from official_resource where plan=? and kind='SBC' and url=?",
                (pid, url),
            ).fetchone():
                db.execute(
                    "insert into official_resource values(?,'SBC',?,?,'issuer on-exchange base document')",
                    (pid, r["contract"], url),
                )
        db.execute("replace into imported values(?,?)", (key, log))

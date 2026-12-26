"""Bind RMHP consumer exchange SBCs to private Colorado listings."""

import json
import re
import subprocess
from pathlib import Path

import duckdb
import pdfplumber

from scripts.marketplace_anthem_sbc import BASE, BASE_SHA, normalized
from scripts.national_colorado import US
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CACHE = Path("/home/timothycrosley/Projects/benefitpredict/build/co27")
PROOF = (
    ROOT / "reports/national-coordination/discovery/co-97879-v1-3j14_w5o/review.json"
)
SHA = "80312bf4c657d72d24973fbedc30a9208f6316025b6787ba105774ef629e6eec"
RETAIL = Path(__file__).with_name("national_colorado_retail.json")
PIN = "dd5e2a3e1882f2b14bd813866f36b8871f7effa5577b91bc7cf8b9584b811d63"
NETWORKS = {"035": "CON001", "038": "CON002", "042": "CON003", "044": "CON004"}


def limits(text):
    return [
        [int(n.replace(",", "")) * 100 for n in pair]
        for pair in re.findall(r"\$([\d,]+) Individual / ?\$([\d,]+) Family", text)
    ]


def office(text, row, key, tiered):
    # CMS cross-checks only the lowest tier. Preserve the issuer's full terms.
    if tiered:
        designated, regular = text.removeprefix("Designated Network: ").split(
            " Network: "
        )
        require(
            text.startswith("Designated Network: ") and regular, "Missing second tier"
        )
        text = designated
    copay, coins = (row[key + "_" + s] for s in ("copay", "coinsurance"))
    if copay.isdigit():
        expected = "$" + copay + " copay /visit, deductible does not apply"
        require(coins == "Not Applicable", "Unexpected coinsurance")
    else:
        expected = {
            ("No Charge", "Not Applicable"): "No Charge, deductible does not apply",
            ("Not Applicable", "No Charge after deductible"): "0% coinsurance",
            ("Not Applicable", "50 Coinsurance after deductible"): "50% coinsurance",
            (
                "50 Copay after deductible",
                "Not Applicable",
            ): "PCP Visits 1-3: No Charge, deductible does not apply PCP Visits 4+: $50 copay /visit",
        }.get((copay, coins))
    require(text == expected, "Unexpected RMHP office terms")


def design(pid, proof, item, row, pin):
    path = CACHE / (pid + "-01.pdf")
    url = f"https://www.uhc.com/ifp/sbc.{pid}-01.en.2027.pdf"
    require(
        hashfile(path) == pin == proof["sbc_sha256"]
        and proof["sbc"] == url == item["links"]["Summary of benefits"]
        and item["network"] == proof["network"],
        "RMHP document identity",
    )
    tiered = pid.startswith("97879CO035")
    require(
        row["candidate_2027"]
        and row["sbc_url"] == url.replace("-01.en.", "-00.en.")
        and row["network_id"] == NETWORKS[pid[7:10]]
        and row["integrated_oop"] == "Yes"
        and row["multi_tier"] == ("Yes" if tiered else "No"),
        "CMS product controls",
    )
    page = subprocess.check_output(
        ["pdftotext", "-layout", "-l", "1", path, "-"], text=True
    )
    title = normalized(re.sub("Coverage for:.*", "", "\n".join(page.splitlines()[1:3])))
    require(
        title == item["name"]
        and "01/01/2027 - 12/31/2027" in page
        and "Rocky Mountain Health Maintenance Organization, Inc." in page
        and proof["finder"].removeprefix("https://") in page
        and "Plan Type: HMO" in page
        and "after your deductible has been met, if a deductible applies"
        in normalized(page),
        "Issuer title, period or network",
    )
    with pdfplumber.open(path) as pdf:
        questions, services = [p.extract_tables()[0] for p in pdf.pages[:2]]
    answers = [normalized(r[1]) for r in questions]
    ded, oop, rx = (limits(answers[i]) for i in (1, 4, 3))

    def pair(key):
        return [row[key + "_" + s + "_cents"] for s in ("individual", "family")]

    require(
        len(ded) == (2 if tiered else 1)
        and answers[1].startswith("Designated Network:" if tiered else "Network:")
        and ded[0] == pair("medical_ded" if rx else "ded")
        and oop == [pair("oop")]
        and row["integrated_ded"] == ("No" if rx else "Yes")
        and (
            (
                rx == [pair("drug_ded")]
                and "Deductible does not apply to Tier 1 and Tier 2 drugs."
                in answers[3]
            )
            or answers[3] == "No."
        ),
        "RMHP limits " + pid,
    )
    terms = {}
    for idx, key, label in (
        (2, "primary", "Primary care visit"),
        (3, "specialist", "Specialist visit"),
    ):
        _, service, value, outside, restriction = map(normalized, services[idx])
        require(
            service.startswith(label)
            and outside == "Not Covered"
            and restriction == "None"
            and row[key + "_coverage"] == "Covered",
            "RMHP service scope",
        )
        office(value, row, key, tiered)
        terms[key] = value
    return {
        "name": title,
        "metal": item["metal"],
        "network": item["network"],
        "contract": pid + "-01",
        "source": url,
        "source_sha": pin,
        "counties": sorted(proof["fips"]),
        "deductibles": ded,
        "limit": oop[0],
        "drug": answers[3] if rx else None,
        "services": terms,
        "cms_control_sha": BASE_SHA,
        "scope": "2027 issuer exchange summary, standard version only. The CMS file links to a different variant and serves only as a cross-check.",
    }


def review():
    require(
        hashfile(PROOF) == SHA
        and hashfile(BASE) == BASE_SHA
        and hashfile(RETAIL) == PIN,
        "RMHP inputs changed",
    )
    proof = json.loads(PROOF.read_bytes())["plans"]
    pins = json.loads(RETAIL.read_bytes())
    items = {}
    counties = set()
    for file in sorted((US / "CO27").glob("*.json")):
        data = json.loads(file.read_bytes())
        require(data["year"] == 2027, "Colorado catalog year")
        for item in data["plans"]:
            pid = item["id"]
            if not pid.startswith("97879CO"):
                continue
            require(
                (pid, file.stem) not in counties
                and item == items.setdefault(pid, item),
                "CO plan collision",
            )
            counties.add((pid, file.stem))
    require(
        len(counties) == 608
        and counties == {(pid, c) for pid, r in proof.items() for c in r["fips"]},
        "CO scope",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        rows = d.execute(
            """select to_json(b) from read_parquet(?) b where state='CO' and starts_with(plan_id,'97879CO')
              and published='Yes' and effective='2027-01-01' and expires='2027-12-31'""",
            [str(BASE)],
        ).fetchall()
    controls = {r["plan_id"]: r for r in (json.loads(raw) for (raw,) in rows)}
    require(
        len(rows) == len(controls) == 38
        and controls.keys() == items.keys() == proof.keys(),
        "RMHP roster",
    )
    return {
        pid: design(pid, r, items[pid], controls[pid], pins[pid]["sha256"])
        for pid, r in proof.items()
    }


def apply(db):
    """No changes to supply, plan identities, price attribution or premium counts."""
    records = review()
    expected = {
        (pid, c, r["network"]) for pid, r in records.items() for c in r["counties"]
    }
    actual = set(
        db.execute(
            "select plan,county,name from offering where state='CO' and plan like '97879CO%'"
        )
    )
    require(actual == expected, "Existing RMHP scope changed")
    with db:
        db.execute(
            "create table if not exists co_rmhp_design(plan primary key,terms not null)"
        )
        db.execute("delete from co_rmhp_design")
        db.executemany(
            "insert into co_rmhp_design values(?,?)",
            [(p, json.dumps(r, sort_keys=True)) for p, r in records.items()],
        )
        db.execute("replace into imported values('co_rmhp_design',?)", (SHA,))

"""Offline Virginia Tiered PCP issuer and preliminary area checks."""

import csv
import html
import json
import sqlite3
from collections import Counter
from pathlib import Path

import duckdb

from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import REPORT, ROOT
from scripts.discovery_va_kp import CMS, SCC, pages
from scripts.discovery_va_kp import PINS as KP_PINS

HERE = Path("build/discovery-va-consumer")
INDEX = ROOT / "raw/national-coverage/va-issuer-gpi5d2pu/anthem-plans"
FOOTPRINT = ROOT / "staging/national-coverage/va2027-kicuioo2/footprints.parquet"
APPROVAL = Path("build/discovery-va/approval.pdf")
PINS = {k: v for k, v in KP_PINS.items() if k == SCC or k.parent == CMS}
PINS.update(
    {
        INDEX: "1e0f136ca61566e21eb8b43c2856fd704d25d8666453816499953bed27993e1a",
        FOOTPRINT: "79eb1b656e0285c19d3f39a6388ad6ad4d28c4bf472d75b72cd20429291b22aa",
        APPROVAL: "9f66736d6c7976428c298c13fcc382bc0acfde22ea19ad4b7d0d90ebca169bd3",
        HERE
        / "0HAX.html": "0b8b06a7070da6c345ac92744a7689be1e4ff158809fe57ac2b9b88a01aa54db",
        HERE
        / "0HAX.json": "d1655e48338d44901e54c631d899fbea731e798820ec5693b8512089a63b3766",
        HERE
        / "0HAX.pdf": "5f12581036e4683fe42e16910399a2eb5041a8e72e21da0d0e9213b0092e5cf6",
        HERE
        / "0J2W.html": "d7a02781ee5079a41dc35af2b2206701dbf379af50d3db75f2bc2d82874aa7ee",
        HERE
        / "0J2W.json": "5f81ad7bdd6f9f44bdc8bc6e6a06dbd8ed9edc1c9e6d818c564581ed6ac67e1b",
        HERE
        / "0J2W.pdf": "cdd444a6ccb5f856fef43846db9a87d5d39580e03eb0864773c834167bfc6405",
        HERE
        / "0HAX-eoc.pdf": "3595d3865fd23692785f7940580b3a3cb30c79ddd2dae0a0d5caa3e5928c40ad",
        HERE
        / "0J2W-eoc.pdf": "1d5607f51ad264373f14e5055b7aaf665826f07f09073049bd5e550bf8ebaf4c",
    }
)
CODES = {"88380VA0990054": "0HAX", "88380VA0990056": "0J2W"}
NETWORK = "Pathway X Tiered PCP & Hospital"
AREAS = {"7": 20, "9": 15, "10": 11}


def public_form(data, name, code):
    rows = [v for v in data if v["language"] == "English"]
    require(len(rows) == 1, "Ambiguous public summary")
    r = rows[0]
    require(
        (
            r["contractCode"],
            r["planName"],
            r["excngPlnId"],
            r["state"],
            r["marketUnit"],
            r["planType"],
            r["coveragePeriod"],
            html.unescape(r["networkID"]),
        )
        == (
            code,
            name,
            "On",
            "VA",
            "Individual",
            "HMO",
            "01/01/2027 - 12/31/2027",
            NETWORK,
        ),
        "Tiered contract mismatch",
    )
    return r["sbcId"]


def proof(pid, p):
    code = CODES[pid]
    name = p["name"]
    link = "https://www.sbc.anthem.com/dps/ccd" + code
    eoc = "https://eoc.anthem.com/eocdps/" + code + "IND01012027"
    (issuer,) = [
        v
        for v in json.loads(INDEX.read_bytes())
        if v["plan_id"] == pid and 2027 in v["years"]
    ]
    require(
        issuer["marketing_name"] == name
        and issuer["summary_url"].replace("http://", "https://") == link
        and issuer["plan_id_type"] == "HIOS-PLAN-ID",
        "Index mismatch",
    )
    require(
        (
            p["network"],
            p["service_area"],
            p["exchange"],
            p["published"],
            p["validation"],
        )
        == ("VAN002", "VAS004", "Both", "Yes", "System Validated"),
        "Preliminary scope",
    )
    sbc_id = public_form(
        json.loads((HERE / f"{code}.json").read_bytes())["data"], name, code
    )
    s = pages(HERE / f"{code}.pdf")
    contract = pages(HERE / f"{code}-eoc.pdf")
    require(
        f"VA/IND/{name}/{code}/01-27" in s[0]
        and eoc in s[0]
        and "01/01/2027 - 12/31/2027" in s[0],
        "SBC mismatch",
    )
    terms = {
        "0HAX": (3700, 7400, 11000, 22000, 40),
        "0J2W": (1250, 3750, 8150, 16300, 50),
    }
    d, f, limit, family, ordinary = terms[code]
    require(
        all(
            t in s[0]
            for t in (
                f"${d:,}/person",
                f"${f:,}/family",
                f"${limit:,}/person",
                f"${family:,}/family",
            )
        ),
        "SBC limits",
    )
    require(
        all(
            t in s[1]
            for t in (
                "$5/visit, deductible",
                f"${ordinary}/visit,",
                "as EPHC",
                "25% coinsurance",
                "Do you need a referral     Yes.",
            )
        ),
        "PCP evidence",
    )
    cover = " ".join(contract[0].split())
    require(
        name in cover
        and "VA_ONHIX_HMO_01-27 " + code in cover
        and "except for the City of Fairfax, the Town of Vienna, and the area east of State Route 123"
        in cover
        and "Reside in the Service Area applicable" in contract[100],
        "EOC scope",
    )
    return {
        "plan": p,
        "code": code,
        "summary_link": link,
        "summary_id": sbc_id,
        "contract_link": eoc,
        "network_label": NETWORK,
        "deductible_usd": [d, f],
        "oop_usd": [limit, family],
        "pcp_usd": {"designated_EPHC": 5, "ordinary_in_network": ordinary},
        "specialist": "25% after deductible, referral required",
    }


def check_scope(row, carrier):
    require(
        (row["network"], row["service_area"]) == ("VAN002", "VAS004")
        and row["rating_area"] in AREAS,
        "Wrong network or area",
    )
    zips = row["zips"].split()
    require(
        carrier.get(row["county"]) == zips and row["partial"] == str(int(bool(zips))),
        "Issuer footprint conflict",
    )


def audit():
    require(all(digest(p) == d for p, d in PINS.items()), "Source drift")
    require(
        "HealthKeepers, Inc. ATEM-134903117 All"
        in " ".join(pages(APPROVAL)[0].split()),
        "Regulator approval drift",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        carrier = dict(
            db.execute(
                "select county,zip_limits from read_parquet(?) where issuer='88380'",
                [str(FOOTPRINT)],
            ).fetchall()
        )
    require(len(carrier) == 129 and len(carrier["51059"]) == 37, "Issuer controls")
    with (CMS / "plans.csv").open() as f:
        plans = {
            r["hios_id"]: proof(r["hios_id"], r)
            for r in csv.DictReader(f)
            if r["hios_id"] in CODES
        }
    require(plans.keys() == CODES.keys(), "Missing plan")
    with (CMS / "offerings.csv").open() as f:
        rows = [
            r
            for r in csv.DictReader(f)
            if r["issuer"] == "88380" and r["year"] == "2027"
        ]
    db = sqlite3.connect(f"file:{REPORT}/inventory.sqlite?mode=ro", uri=True, timeout=2)
    try:
        for pid, plan in plans.items():
            bands = db.execute(
                "select area,count(distinct band),count(*) from preliminary_rate where plan=? group by area",
                (pid,),
            ).fetchall()
            require(
                set(bands) == {(a, 51, 51) for a in AREAS}, "Area schedule mismatch"
            )
            part = [r for r in rows if r["hios_id"] == pid]
            for r in part:
                check_scope(r, carrier)
            region = {
                r["county"]
                for r in rows
                if r["rating_area"] in AREAS and r["network"] == "VAN001"
            }
            require(
                Counter(r["rating_area"] for r in part) == AREAS
                and {r["county"] for r in part} == region
                and len(region) == 46,
                "Regional mismatch",
            )
            plan["preliminary_only"] = part
    finally:
        db.close()
    return {
        "plans": plans,
        "sha256": {str(p): v for p, v in PINS.items()},
        "scope": "Issuer footprint corroborates preliminary rows only. Preserve Fairfax County ZIP limits, City of Fairfax, Town of Vienna and east of SR 123 exclusions. No eligibility, negotiated price or premium verified.",
    }


if __name__ == "__main__":
    (HERE / "tiered.json").write_text(
        json.dumps(audit(), sort_keys=True, indent=2) + "\n"
    )

"""Virginia whole-county and ZIP-limited corroboration. No transfer of prior rates or networks."""

import csv
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import duckdb

from scripts import marketplace_va_sentara as sentara
from scripts.marketplace_basket import geography
from scripts.marketplace_discovery import clean
from scripts.marketplace_extensions import validate_files
from scripts.marketplace_illinois_areas import AREAS, PINS_IL
from scripts.marketplace_virginia import KP, SBCS
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

LABEL = "VA issuer county scope corroborated by preliminary CMS, price unverified"
RAW = ROOT / "raw/national-coverage"
META = "196302602acf48dc3fd00ec47d716d2fb857adfcc4de4b0e99e7d59f371a736c"
SCC = "b55bd149f7d433693f03cb10707521d7e96470fc70a02aa80069feda53fa3d85"
APPROVAL = "9f66736d6c7976428c298c13fcc382bc0acfde22ea19ad4b7d0d90ebca169bd3"
URL = "https://www.scc.virginia.gov/media/sccvirginiagov-home/consumer-home/insurance/life--health/tips-guides--publications/ratedataandmap2027.pdf"
ISSUER = "084298cd3e2a7f3cfb66099ac82f04494c00b7107de6329ea688b53771f4ec2b"
SCOPES = {
    "24251": ("UHLC-134951898", "5, 7, 10, 11, 12", "VAN011", "VAS011"),
    "88380": ("ATEM-134903117", "All", "VAN001", "VAS003"),
    "20507": ("OPHL-134951183", "All", "VAN001", "VAS001"),
    "95185": ("KPMA-134938101", "7, 10, 12", "VAN001", "VAS002"),
}


def page(path, n, mode="-raw"):
    return subprocess.check_output(
        ["pdftotext", mode, "-f", str(n), "-l", str(n), str(path), "-"], text=True
    )


def receipt(folder, pin, filename):
    log = folder / "requests.jsonl"
    require(hashfile(log) == pin, "VA receipt drift")
    (row,) = [
        r
        for line in log.read_text().splitlines()
        if (r := json.loads(line))["file"] == filename
    ]
    path = folder / filename
    require(row["status"] == 200 and hashfile(path) == row["sha256"], "VA source drift")
    return path, {
        "url": clean(row["url"]),
        "sha256": row["sha256"],
        "retrieved": row["at"],
    }


def issuer_proofs(plans):
    evidence = sentara.evidence(plans)
    for issuer, filename in (("24251", "uhc-plans"), ("88380", "anthem-plans")):
        path, source = receipt(RAW / "va-issuer-gpi5d2pu", ISSUER, filename)
        for r in json.loads(path.read_bytes()):
            pid = r["plan_id"]
            if not pid.startswith(issuer) or pid not in plans or 2027 not in r["years"]:
                continue
            require(
                pid not in evidence
                and r["plan_id_type"] == "HIOS-PLAN-ID"
                and r["marketing_name"] == plans[pid]["name"],
                "VA issuer title",
            )
            if issuer == "24251":
                require(
                    r["summary_url"].endswith(pid + "-01.en.2027.pdf"),
                    "VA UHC exchange variant",
                )
            tiers = [v["network_tier"] for v in r["network"]]
            require(tiers and all(tiers), "VA missing tier labels")
            evidence[pid] = {
                "issuer_source": source,
                "issuer_tier_labels": tiers,
                "summary_link": clean(r["summary_url"]),
            }
    for pid, p in plans.items():
        if pid.startswith("95185"):
            filename = pid + "-01-en-2027.pdf"
            path = RAW / "va2027" / filename
            require(
                hashfile(path) == SBCS[pid]
                and p["name"] in " ".join(page(path, 1).split()),
                "VA Kaiser SBC",
            )
            evidence[pid] = {
                "issuer_source": {"url": KP + filename, "sha256": SBCS[pid]}
            }
    require(set(evidence) == set(plans), "VA missing plan evidence")
    return evidence


def eligible(p, row, whole):
    issuer = p["issuer"]
    _, areas, network, area = SCOPES[issuer]
    return (
        p["exchange"] == "Both"
        and p["published"] == "Yes"
        and p["plan_type"] == "HMO"
        and p["effective"] == "2027-01-01"
        and p["expiration"] == "2027-12-31"
        and p["hios_id"] != "95185VA0530001"  # conflicting MD brochure row
        and p["network"] == network
        and p["service_area"] == area  # excludes narrower tiered service area
        and all(
            p[k] == row[k] for k in ("issuer", "hios_id", "network", "service_area")
        )
        and row["partial"] == "0"
        and not row["zips"]
        and row["county"] in whole
        and (areas == "All" or row["rating_area"] in areas.split(", "))
    )


def preliminary(filename):
    path = AREAS / filename
    require(hashfile(path) == PINS_IL[path], "VA RBIS digest")
    with path.open() as f:
        for r in csv.DictReader(f):
            if r["year"] == "2027" and r["state"] == "VA" and r["issuer"] in SCOPES:
                yield r


KP_ZIP = (
    ROOT / "reports/national-coordination/discovery/va95185-zips-v1-k5gkmtyj/kp.json"
)
ZIP_SHA = "5c54f9e7e035d9b050e104a2f03f10c74aa1a8be2762ed56296f6c71772d25bc"


def partial_kaiser(folder, whole):
    """Use SCC county assignments. CMS identifies ZIPs at service-area level only."""
    require(hashfile(KP_ZIP) == ZIP_SHA, "Kaiser ZIP review changed")
    proof = json.loads(KP_ZIP.read_bytes())
    blocked = set(proof["issuer_partial_zips"])
    text = page(RAW / "va2027/kp.pdf", 22, "-layout")
    fauquier = set(
        re.findall(
            r"\b[0-9]{5}\b",
            text.split("Fauquier County includes the following ZIP codes:")[1].split(
                "."
            )[0],
        )
    )
    require(
        blocked == {"20135", "22960", "23117"}
        and hashfile(RAW / "va2027/kp.pdf")
        == "afeab896f38725ee3053b5a81dadf259ae8bcf22f98e3aada900161e2d12ba24",
        "Kaiser brochure drift",
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        scope = dict(
            d.execute(
                "select county,zip_limits from read_parquet(?) where issuer='95185' and len(zip_limits)>0",
                [str(folder / "footprints.parquet")],
            ).fetchall()
        )
    prior = {p: r for (p, c), r in whole.items() if p.startswith("95185VA")}
    ledger = {(r["hios_id"], r["county"]): r for r in proof["partial_counties"]}
    accepted = {}
    for r in preliminary("offerings.csv"):
        p, c = r["hios_id"], r["county"]
        if p not in prior or r["partial"] != "1":
            continue
        zips = r["zips"].split()
        check = ledger[p, c]
        require(
            all(check[k] == v for k, v in r.items())
            and not check["brochure_conflict"]
            and all(
                prior[p][k] == r[k]
                for k in ("issuer", "network", "service_area", "year", "state")
            )
            and sorted(zips) == sorted(scope[c])
            and len(zips) == len(set(zips))
            and all(len(z) == 5 and z.isdigit() for z in zips),
            "Restricted ZIP mismatch",
        )
        if blocked.intersection(zips) or check["address_required"]:
            continue
        if c == "51061":
            require(
                len(fauquier) == 25 and set(zips) == fauquier,
                "Fauquier issuer mismatch",
            )
        accepted[p, c] = (
            prior[p]
            | r
            | {
                "zip_review": ZIP_SHA,
                "county_assignment": "Virginia SCC filing and Kaiser page 22"
                if c == "51061"
                else "Virginia SCC filing",
                "cms_zip_scope": "Service area only. County assignment uses the SCC filing.",
                "limitations": "Only listed ZIPs within this county. Confirm address and enrollment eligibility with the exchange.",
            }
        )
    require(
        len(accepted) == 60
        and {c for p, c in accepted} == {"51033", "51047", "51061", "51085", "51193"},
        "Restricted count",
    )
    return accepted


def review(folder):
    meta = folder / "metadata.json"
    require(
        hashfile(meta) == META
        and hashfile(ROOT / "raw/parity20/filing-c64fedcfdff7c6cb") == SCC,
        "VA regulator footprint",
    )
    validate_files(folder, json.loads(meta.read_bytes())["files"])
    approval = ROOT / "staging/national-coverage/va-proof-8cd017s5/approval.pdf"
    require(hashfile(approval) == APPROVAL, "VA HIX source drift")
    hix = (
        " ".join(page(approval, 1, "-layout").split())
        .split("ON and OFF Health Insurance Marketplace (HIX)")[1]
        .split("INDIVIDUAL OFF HIX")[0]
    )
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        filings = {
            pid: (issuer, carrier, name, metal, submission)
            for pid, issuer, carrier, name, metal, submission in d.read_parquet(
                str(folder / "plans.parquet")
            )
            .project("plan_id,issuer,carrier,name,metal,submission")
            .fetchall()
        }
        scope = (
            d.read_parquet(str(folder / "footprints.parquet"))
            .filter("len(zip_limits)=0")
            .project("issuer,county")
            .fetchall()
        )
    whole = {i: {c for issuer, c in scope if issuer == i} for i in SCOPES}
    plans = {p["hios_id"]: p for p in preliminary("plans.csv")}
    proofs = issuer_proofs(plans)
    results = {}
    for r in preliminary("offerings.csv"):
        pid, c, i = r["hios_id"], r["county"], r["issuer"]
        p = plans[pid]
        if not eligible(p, r, whole[i]):
            continue
        issuer, carrier, name, metal, submission = filings[pid]
        serff, areas, _, _ = SCOPES[i]
        require(
            issuer == i == pid[:5]
            and carrier + " " + serff + " " + areas + " " in hix
            and name.replace("0 Dollar", "$0") == p["name"]
            and metal.lower() == p["metal"].lower().removeprefix("expanded "),
            "VA filing mismatch " + pid,
        )
        require((pid, c) not in results, "Duplicate VA scope")
        results[pid, c] = (
            p
            | r
            | proofs[pid]
            | {
                "carrier": carrier,
                "filing": submission,
                "serff": serff,
                "scope": LABEL,
                "approval_sha": APPROVAL,
                "footprint_sha": SCC,
                "preliminary_sha": PINS_IL[AREAS / "offerings.csv"],
                "plan_sha": PINS_IL[AREAS / "plans.csv"],
                "limitations": "Check ZIP, enrollment and catastrophic eligibility separately. Tier labels do not establish participation.",
            }
        )
    require(
        Counter(pid[:5] for pid, c in results)
        == {"20507": 1596, "24251": 880, "88380": 1664, "95185": 156}
        and all(
            {c for pid, c in results if pid == plan} == whole[plan[:5]]
            for plan in {pid for pid, c in results}
        ),
        "VA unexpected service area",
    )
    results.update(partial_kaiser(folder, results))
    return results


def merge(db, records, rucc):
    with db:
        for (pid, c), r in records.items():
            carrier = r["carrier"]
            prior = db.execute(
                "select carrier,network,name,basis from catalog where state='VA' and year=2027 and plan=?",
                (pid,),
            ).fetchall()
            require(
                not prior or prior == [(carrier, None, None, None)],
                "VA catalog collision",
            )
            if not prior:
                db.execute(
                    "insert into catalog values('VA',2027,?,?,null,null,null)",
                    (pid, carrier),
                )
            detail = json.dumps(r, sort_keys=True)
            source = r["issuer_source"]
            zip_status = (
                "Only within this county: "
                + r["zips"]
                + " · "
                + r["county_assignment"]
                + ". Confirm the address before enrollment."
                if r.get("zip_review") == ZIP_SHA
                else "unverified"
            )
            existing = db.execute(
                "select prior,network,services,negotiated,scoped,weight from offering where state='VA' and plan=? and county=?",
                (pid, c),
            ).fetchone()
            if existing:
                require(
                    db.execute(
                        "select zip_status from official_supply where plan=? and county=?",
                        (pid, c),
                    ).fetchone()
                    == (zip_status,)
                    and existing == (LABEL, None, 0, 0, 0, 0)
                    and db.execute(
                        "select detail from listing_proof where plan=? and county=?",
                        (pid, c),
                    ).fetchone()
                    == (detail,)
                    and db.execute(
                        "select premium_ready,standard_benefits != exists(select 1 from official_benefit b where b.plan=official_supply.plan and json_extract(b.terms,'$.plan')=b.plan and json_extract(b.terms,'$.name')=official_supply.name),sha,name,metal from official_supply where state='VA' and plan=? and county=?",
                        (pid, c),
                    ).fetchone()
                    == (0, 0, source["sha256"], r["name"], r["metal"]),
                    "VA listing drift",
                )
            else:
                db.execute(
                    "insert into offering values('VA',?,?,?,?,null,null,null,?,0,0,0,0,256)",
                    (c, pid, pid[:5], carrier, LABEL),
                )
                db.execute(
                    "insert into official_supply values('VA',?,?,?,?,null,0,0,?,?,?,0,?)",
                    (
                        c,
                        pid,
                        r["name"],
                        r["metal"],
                        zip_status,
                        source["sha256"],
                        rucc[c],
                        r["filing"],
                    ),
                )
                db.execute("insert into listing_proof values(?,?,?)", (pid, c, detail))
            db.execute(
                "insert or ignore into source values(?,?)",
                (source["url"], source["sha256"]),
            )
            db.execute(
                "insert or ignore into contribution values('2027_listing',?,'discovery',?)",
                (pid + "/" + c, r["preliminary_sha"]),
            )
        db.execute("insert or ignore into source values(?,?)", (URL, APPROVAL))
        db.execute(
            "replace into imported values('va_remaining',?)",
            (json.dumps([META, APPROVAL, ISSUER, sentara.LOG]),),
        )


def apply(db):
    saved = db.execute("select version from imported where name='virginia'").fetchone()
    if not saved:
        return
    records = review(Path(saved[0]))
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        geography(d)
        rucc = dict(
            d.execute("select county,rucc from geo where state='VA'").fetchall()
        )
    merge(db, records, rucc)

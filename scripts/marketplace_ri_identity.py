"""RI chart identity evidence only. Never substitute synthetic rates or publish."""

import argparse
import csv
import json
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from scripts.marketplace_kentucky import RAW, SOURCE, urr
from scripts.marketplace_or_individual import (
    BANDS,
    CMS,
    DATES,
    SHA,
    metadata,
    premiums,
    read_warehouse,
)
from scripts.national_oregon import CURVE
from scripts.national_release import hashfile
from scripts.national_sbc import examples
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

FOLDER = ROOT / "reports/national-coordination/discovery/ri-identities-v1-pj3jhfu6"
AUDIT = FOLDER / "audit.json"
PIN = "e57531c40a7b63b54ddd0858093af4fadf5a5e1c20eeb3179e658741ba51221b"
BASE = ROOT / "staging/national-coverage/rbis-benefits-x4mn7_zp/base.parquet"
BASE_SHA = "1d7fdc8418f72bf2d4937045ad5843b5610c173d45a711a622e14a35b42ad812"
WHY = "Identity evidence from three rounded age examples and exact issuer, metal and plan family. The exchange chart does not print HIOS IDs. Do not treat calibrated URR values, rounded examples or historical 2026 age rows as 2027 age schedules."
STANDARD = "77514RI0010011"
LIMITED = "77514RI0010001"
CHANGE = {
    "RI27-02": ("1500/3000", "1600/3200"),
    "RI27-15": ("7000/14000", "7100/14200"),
    "RI27-16": ("6300/12600", "6700/13400"),
}
SERFF = {"15287": "BCBS-134900509", "77514": "NHRI-134944757"}
RECEIPTS = [
    {
        "retrieved": "2026-12-25",
        "reader": "web text",
        "url": "https://ohic.ri.gov/regulatory-review/rate-review",
        "result": "2027 individual filing references",
        "ids": SERFF,
    },
    {
        "retrieved": "2026-12-25",
        "reader": "web text",
        "url": "https://filingaccess.serff.com/sfa/home/RI",
        "reason": "access restriction",
        "detail": "Robot verification required. No further requests.",
        "potential": 90,
    },
    {
        "retrieved": "2026-12-25",
        "reader": "official-domain search",
        "domains": ["ohic.ri.gov", "bcbsri.com", "nhpri.org"],
        "reason": "insufficient matching evidence",
        "detail": "2027 individual plan pages and summary changes did not supply a complete approved age table for either SERFF number.",
        "potential": 90,
    },
]


def rounded(cents):
    return [(cents * CURVE[age - 14] + 50000) // 100000 for age in (21, 40, 60)]


def family(name):
    return re.split(r" [0-9]+/[0-9]+", name)[0].removesuffix(" Plan")


def choose(record, filings):
    matches = [
        p
        for p, r in filings.items()
        if r["metal"] == record["metal"]
        and r["serff"] == SERFF[p[:5]]
        and family(r["name"]) == family(record["name"])
        and rounded(int(r["base"] * 100)) == record["whole_dollars"]
    ]
    require(matches == [record["hios_id"]], "Ambiguous three-age identity")
    return matches[0]


def pdf(path):
    return " ".join(
        subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True).split()
    )


def document_links(a, p, nh):
    old = RAW / "sbc-9cd9996b090ad314"
    require(
        hashfile(old) == a["hashes"][str(old)] and "Abortion (except" in pdf(old),
        "Limited SBC",
    )
    require(
        nh.index("10001-06")
        < nh.index("This plan does not cover abortion except in limited situations.")
        < nh.index("10011-01"),
        "Issuer section ordering",
    )
    out = {}
    for code, x in a["nhpri_primary_variants"].items():
        ref = p if code == "01" else p["variants"][code]
        old_url = p["links"]["Summary of benefits"] if code == "01" else ref["sbc"]
        url = x["chart_standard"]
        require(
            old_url == x["current_link_limited"]
            and old_url in nh
            and url in nh
            and "10001-" + code in old_url
            and "10011-" + code in url,
            "Issuer SBC link",
        )
        path = FOLDER / (code + ".pdf")
        require(hashfile(path) == x["sha256"], "SBC bytes")
        text = pdf(path)
        require(
            "01/01/2027" in text
            and "12/31/2027" in text
            and "Plan Type: HMO" in text
            and x["deductible"] in text[:260]
            and text.index("Other Covered Services (Limitations")
            < text.index("Abortion")
            and "Abortion (except" not in text,
            "Wrong coverage variant",
        )
        limits = [
            int(s.replace(",", ""))
            for s in re.findall(r"\$([0-9,]+) (?:Individual|Family)", text)[:4]
        ]
        require(
            limits
            == [
                ref["ded"][0],
                ref["family"]["ded"][0][1],
                ref["max"][0],
                ref["family"]["max"][0][1],
            ]
            and examples(text) == ref["examples"],
            "Benefit evidence",
        )
        out[code] = {
            "plan_id": STANDARD,
            "variant": STANDARD + "-" + code,
            "effective": DATES[0],
            "expires": DATES[1],
            "path": str(path),
            "url": url,
            "sha256": x["sha256"],
            "limits_usd": limits,
            "examples_usd": examples(text),
            "separate_variant": LIMITED + "-" + code,
            "separate_url": old_url,
            "separate_status": "limited issuer section, excluded from chart match",
        }
    require(set(out) == {"01", "04", "05", "06"}, "Variant scope")
    return out


def federal(ids):
    with read_warehouse() as z:
        found = {}
        for r in metadata(z, "INSURANCE_PLAN"):
            p = r["HIOS Plan ID"]
            if p not in ids:
                continue
            require(
                p not in found
                and [r["Plan Effective Date"], r["Plan Expiration Date"]] == DATES
                and r["QHP\\Non QHP"] == "Both"
                and r["Plan Published Indicator"] == "Yes"
                and r["Life Cycle Status Name"].strip() == "System Validated"
                and r["Service Area ID"] == "RIS001"
                and r["Network ID"] == "RIN001"
                and r["Dental Only Plan"] == "No"
                and r["Market Coverage"] == "Individual",
                "NHPRI scope",
            )
            found[p] = r
        require(found.keys() == ids, "NHPRI IDs")
        (scope,) = [
            r
            for r in metadata(z, "ISSUER_SERVICE_AREA")
            if r["HIOS Issuer ID"] == "77514"
            and r["Service Area ID"] == "RIS001"
            and r["Market"] == "Individual"
        ]
        require(
            scope["State"] == "Yes"
            and scope["Partial County"] == "No"
            and not scope["Service Area Zip Code (s) "],
            "Statewide scope",
        )

        def historical(x):
            require(
                x[1:3] == ["2026-01-01", "2026-12-31"]
                and x[3] in BANDS
                and x[5] == "Rating Area 1",
                "Review current rates",
            )
            return (x[0], "1", x[3]), (x[1], x[2])

        stale = premiums(z, {(p, "1") for p in ids}, parser=historical)
    return {
        "plans": found,
        "service_area": scope,
        "historical_2026_rows": len(stale),
        "reason": "stale source",
        "files": dict(Counter(v[2] for v in stale.values())),
    }


def build(issuer_cache):
    require(hashfile(AUDIT) == PIN and hashfile(BASE) == BASE_SHA, "RI inputs")
    a = json.loads(AUDIT.read_bytes())
    pages = {}
    for key in ("nh", "blue"):
        path = issuer_cache / key
        require(
            hashfile(path) == a["hashes"]["build/discovery-rhode/" + key], "Issuer page"
        )
        pages[key] = path.read_text()
    filings = urr("RI", 2027)
    ids = {p for p in filings if p.startswith("77514")}
    require(
        len(filings) == 21
        and len(ids) == 7
        and all(r["area_factors"] == {"1": 1} for r in filings.values()),
        "Filing universe",
    )
    with duckdb.connect(config={"threads": 1}) as db:
        terms = {
            p: [ded, fded, oop, foop]
            for p, ded, fded, oop, foop in db.execute(
                "select plan_id,ded_individual_cents,ded_family_cents,oop_individual_cents,oop_family_cents from read_parquet(?) where state='RI' and candidate_2027",
                [str(BASE)],
            ).fetchall()
        }
    rows = []
    seen = set()
    for c, digest in a["counties"].items():
        path = Path(f"site/us/data/RI27/{c}.json")
        require(hashfile(path) == digest, "County catalog")
        data = json.loads(path.read_bytes())
        require(data["year"] == 2027 and len(data["plans"]) == 18, "Catalog shape")
        for p in data["plans"]:
            local = p["id"]
            r = a["plans"][local]
            pid = choose(r, filings)
            f = filings[pid]
            require(
                f["name"] == r["filing_name"]
                and f["submission"] == r["submission"]
                and f["base"] * 100 == r["filing_calibrated_cents"]
                and p["name"] == r["name"]
                and p["issuer"] == r["issuer"]
                and p["metal"] == r["metal"]
                and p["type"] == r["type"]
                and (c, pid) not in seen,
                "Identity drift",
            )
            seen.add((c, pid))
            change = tuple(re.search(r"\d+/\d+", v)[0] for v in (f["name"], p["name"]))
            require(
                change[0] == change[1] or CHANGE.get(local) == change,
                "Deductible variation",
            )
            if pid in ids:
                require(
                    terms[pid]
                    == [
                        v * 100
                        for v in (
                            p["ded"][0],
                            p["family"]["ded"][0][1],
                            p["max"][0],
                            p["family"]["max"][0][1],
                        )
                    ],
                    "NHPRI base amounts",
                )
            elif p["type"] == "PPO":
                require(
                    'aria-label="Get a quote for 2027 '
                    + p["name"].replace(" Plan ", " ")
                    + '"'
                    in pages["blue"],
                    "Blue Cross quote name",
                )
            if local == "RI27-13":
                require(pid == STANDARD, "Primary split")
                variants = document_links(a, p, pages["nh"])
            chart = a["exchange"] + "#page=" + str(r["page"])
            require(
                p["links"]["HealthSource RI comparison"] == chart
                and [(p["rates"]["1"][age - 14] + 50) // 100 for age in (21, 40, 60)]
                == r["whole_dollars"],
                "Anchors",
            )
            rows.append(
                {
                    "county": c,
                    "local_id": local,
                    "plan_id": pid,
                    "issuer": p["issuer"],
                    "name": p["name"],
                    "metal": p["metal"],
                    "plan_type": p["type"],
                    "network": "RIN001" if pid in ids else "",
                    "source": chart,
                    "column": r["column"],
                    "filing": f["serff"],
                    "submission": f["submission"],
                    "changed_label": change[0] != change[1],
                    "evidence": "three-age filing match",
                    "premium_ready": False,
                }
            )
    require(
        len(rows) == 90
        and filings.keys() - {pid for _, pid in seen} == a["alternatives"].keys()
        and LIMITED in a["alternatives"],
        "Other designs",
    )
    candidate = [
        {
            "county": c,
            "plan_id": LIMITED,
            "variant": LIMITED + "-01",
            "effective": DATES[0],
            "expires": DATES[1],
            "network": "RIN001",
            "status": "held candidate outside exchange chart",
        }
        for c in sorted(a["counties"])
    ]
    proof = federal(ids)
    with reservation(8_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="ri-identity-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for key in pages:
            (out / key).write_bytes((issuer_cache / key).read_bytes())
            require(
                hashfile(out / key) == a["hashes"]["build/discovery-rhode/" + key],
                "Page drift",
            )
        for name, group in [("crosswalk", rows), ("held", candidate)]:
            with (out / (name + ".csv")).open("w") as stream:
                writer = csv.DictWriter(stream, fieldnames=group[0])
                writer.writeheader()
                writer.writerows(group)
        for name, doc in [
            ("primary_variants", variants),
            ("federal", proof),
            ("receipts", RECEIPTS),
        ]:
            (out / (name + ".json")).write_text(json.dumps(doc, indent=2))
        manifest = {
            "private": True,
            "plans": 18,
            "listings": 90,
            "held": 5,
            "full_schedules": 0,
            "limitations": WHY,
            "chart_review": a["exchange_checked"],
            "evidence": {"path": str(AUDIT), "sha256": PIN},
            "urr": SOURCE[RAW / "urr2027.zip"],
            "federal": [CMS, SHA],
            "benefits": [str(BASE), BASE_SHA],
            "files": {p.name: hashfile(p) for p in sorted(out.iterdir())},
        }
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--issuer-cache", type=Path, required=True)
    result = build(parser.parse_args().issuer_cache)
    print(result, hashfile(result / "manifest.json"))

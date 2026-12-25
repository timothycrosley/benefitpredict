"""Bind Maine issuer exchange certificates to HIOS variants. Keep county leads separate."""

import argparse
import csv
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from scripts.discovery_rates import URL, digest, require

INDEX = "https://www22.elevancehealth.com/cms-data-index-json/Elevance-Health-Data-Index.json"
PLAN_URL = "https://www22.elevancehealth.com/cms/PLANS_ME.json"
PINS = {
    "directory-index.json": "02fe89a408605635e709112eea1979deaff541891356970d019f19700de6028e",
    "PLANS_ME.json": "354c03606fca0f63d5fc3100f418cd608290ac26e0ad213f4d8ec3d670b293c6",
    "checks.json": "b4bd9cf1db65feda36397878f3e6440da9bce788d4619731305a4037221bb2ee",
    "filings.json": "2b18f8f98726abaac6e4a93535f2a4f317ad978dbcda34a897604f573b5e450b",
    "plans.csv": "571da8641c195d69f910c55c9d04ba8c1977c40a31cc4e080aa7dc355a5e5901",
    "offerings.csv": "90b98fa6225bbe402bb98dbb3a9d3f55a5ce408c5e44e9546b95512a03385962",
}
# Each row independently inspected on the public SBC site, December 25.
ON_EXCHANGE = {
    "00Z2": "Anthem Clear Choice Silver X Tiered 6000",
    "020A": "Anthem Clear Choice Bronze X Tiered 7000 HSA",
    "03GN": "Anthem Catastrophic X HSA",
    "075Z": "Anthem Clear Choice Gold X Tiered 3000",
    "0A82": "Anthem Clear Choice Bronze X Tiered 7500 HSA",
    "0AFH": "Anthem Silver X Tiered 5000",
    "0AGB": "Anthem Bronze X Tiered 8000 HSA",
    "0T2B": "Anthem Clear Choice Silver X Tiered 4500",
}
NETWORK = "Maine HMO Tiered Options"


def check_certificate(text, title, ids):
    body = " ".join(text.split())
    found = re.findall(r"\b\d{5}[A-Z]{2}\d{7}-\d\d\b", body)
    require(
        title in ON_EXCHANGE.values()
        and body.startswith("CERTIFICATE OF COVERAGE " + title + " ")
        and "Off MP Twin" not in body
        and "HIOS Plan ID:" in body
        and len(set(ids)) == 3
        and sorted(found) == sorted(pid + "-01" for pid in ids),
        "Unexpected variant or certificate title",
    )
    require(
        NETWORK in body
        and "Be determined by the Exchange to be a Qualified Individual" in body
        and "Be a resident of the State of Maine" in body
        and "Reside in the service area applicable to this Certificate." in body
        and not re.search(r"\bcount(?:y|ies)\b", body, re.IGNORECASE),
        "Review enrollment criteria and geography",
    )


def listing_code(plan, filing, record):
    pid = plan["plan_id"]
    m = re.fullmatch(
        r"http://www\.sbc\.anthem\.com/dps/ccd([A-Z0-9]{4})", plan["summary_url"]
    )
    title = plan["marketing_name"]
    require(
        m
        and plan["years"] == [2027]
        and plan["last_updated_on"] == "2026-12-12"
        and plan["plan_id_type"] == "HIOS-PLAN-ID"
        and plan["network"]
        == [
            {"network_tier": "PARTICIPATING-TIERONE"},
            {"network_tier": "PARTICIPATING-TIERTWO"},
        ]
        and re.fullmatch(r"48396ME071\d{4}", pid)
        and pid == record["hios_id"] == filing["hios_id"]
        and filing["submission"] == "URR-48396ME-2027-10"
        and title == filing["name"] == ON_EXCHANGE.get(m[1])
        and record["name"] == title.replace(" X", "", 1) + ", Off MP Twin"
        and record["network"] == "MEN002"
        and record["exchange"] == "Both"
        and record["year"] == "2027"
        and record["published"] == "Yes",
        "Ambiguous on/off, year, tier, or identity",
    )
    return m[1]


def review(raw, rbis, filings):
    paths = [raw / p for p in ("directory-index.json", "PLANS_ME.json", "checks.json")]
    paths.extend([filings, rbis / "offerings.csv", rbis / "plans.csv"])
    require({p.name: digest(p) for p in paths} == PINS, "Inputs changed")
    require(
        json.loads(paths[0].read_bytes())["plan_urls"].count(PLAN_URL) == 1,
        "Plan source",
    )
    checks = json.loads(paths[2].read_bytes())
    filed = {
        r["hios_id"]: r
        for r in json.loads(filings.read_bytes())
        if r["issuer"] == "48396"
    }
    with (rbis / "plans.csv").open() as f:
        parents = {r["hios_id"]: r for r in csv.DictReader(f) if r["issuer"] == "48396"}
    with (rbis / "offerings.csv").open() as f:
        areas = [r for r in csv.DictReader(f) if r["issuer"] == "48396"]
    groups = defaultdict(set)
    by_id = {}
    for plan in json.loads(paths[1].read_bytes()):
        if plan["years"] == [2026]:
            continue
        pid = plan["plan_id"]
        require(pid not in by_id, "Duplicate HIOS ID")
        code = listing_code(plan, filed[pid], parents[pid])
        groups[code].add(pid)
        by_id[pid] = code
    require(
        len(by_id) == 24
        and by_id.keys() == filed.keys() == parents.keys()
        and groups.keys() == ON_EXCHANGE.keys(),
        "Plan roster",
    )
    docs = []
    for code, ids in sorted(groups.items()):
        (proof,) = [c for c in checks if c["file"] == code + ".pdf"]
        path = raw / proof["file"]
        require(
            proof["source"] == f"https://eoc.anthem.com/eocdps/{code}IND01012027"
            and digest(path) == proof["sha256"],
            "Issuer source",
        )
        text = subprocess.check_output(
            ["pdftotext", "-layout", str(path), "-"]
        ).decode()
        title = ON_EXCHANGE[code]
        check_certificate(text, title, ids)
        require(
            {parents[pid]["service_area"] for pid in ids}
            == {"MES003", "MES005", "MES006"},
            "Area mismatch",
        )
        docs.append(
            dict(
                proof,
                title=title,
                code=code,
                english_summary=f"https://www.sbc.anthem.com/dps/ccd{code}",
                variants=sorted(pid + "-01" for pid in ids),
            )
        )
    leads = []
    for row in areas:
        pid = row["hios_id"]
        require(
            row["partial"] == "0"
            and not row["zips"]
            and row["network"] == "MEN002"
            and row["service_area"] == parents[pid]["service_area"],
            "Review partial or changed region",
        )
        leads.append(
            dict(row, variant=pid + "-01", contract=by_id[pid], verified_offer=False)
        )
    require(
        len(leads) == len({(r["hios_id"], r["county"]) for r in leads}) == 128
        and set(by_id) == {r["hios_id"] for r in leads},
        "Coverage drift",
    )
    return {
        "checked": "2026-12-25",
        "issuer": "48396",
        "state": "ME",
        "year": 2027,
        "network": NETWORK,
        "issuer_index": INDEX,
        "issuer_plans": PLAN_URL,
        "filings": "https://www.cms.gov/files/zip/urr-puf-2027.zip",
        "preliminary_source": URL,
        "inputs": PINS,
        "contracts": docs,
        "verified_offer_count": 0,
        "preliminary_only": leads,
        "limits": "Exchange documents only. Eligibility requires Maine residence and applicable service area. County assignments remain preliminary. No approved premiums or prices.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "rbis", "filings", "out"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    result = review(a.raw, a.rbis, a.filings)
    with a.out.open("x") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(a.out, digest(a.out))


if __name__ == "__main__":
    main()

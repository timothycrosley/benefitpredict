"""Verify UHC singleton identities against legal organizations. Never import prices."""

import csv
import json
import re
from pathlib import Path

import duckdb

from scripts.discovery_centene_geography import CMS, CMS_URL, PINS, norm
from scripts.discovery_rates import digest, require
from scripts.discovery_uhc import ADMIT
from scripts.national_address import street_keys

LOCAL = Path("build/discovery-legal")
FILES = {
    "1013068808.json": "111ef01e7d33fcd3a8266f159a3f339b8657f131d14607332abfb16a8ee22470",
    "1245275254.json": "8c62a540271e672f24c293a133b7de56af51a8ec5923095fe240887f0f16154c",
    "1275796856.json": "aeabffd8f09bbd0e47f1270371a0e746f6f5606837d807ec79cd0117e501f65c",
    "1407903586.json": "5cacd5277c3792d721d7cf9cd258326b6dfb9b5d067bd175e9ec0d8bf809dd9e",
    "1699754812.json": "add38b7193031c13f2ecdacc452d4142aecda75a81b21cc8ae70ecff687f4948",
    "1720096019.json": "36109bd9b2f4e81fd319a44f0543fb4ee64e3d06b3db60c8f31e8b030af54931",
    "1952306672.json": "e2c64aff8c2051da684ffd00fefd8216b4b7ff1f61bac86ef4b371d167318a33",
    "lubbockheart.com.txt": "56091a1af8a34f71ee31cfd40e1c9b0a5b2a48cf2cf5ab1b9fe168d5ec640592",
    "tx-proof.json": "42b84b578509fa5da828257924a545dd1d78ff3ca601230aaefddc934217cab8",
    "www.hardinmedicalcenter.org.txt": "967c674ef0f5a465f367670be445ea66c55409df6109daf0ce82eaa1b4e93ad4",
    "www.sthph.com.txt": "8bd6b5cb894bda0d670ee37aaa67db715498da7e7ddd79c8b6b8d82f0ea8ae05",
    "www.wardmemorial.com.txt": "3ca84af7ec17ce52231159c47efe1af77eb9e41f634dd8e5fb844e6d1ce52c18",
}
PICK = {
    "1013068808": ["22091", 224],
    "1245275254": ["47081", 590],
    "1275796856": ["28041", 727],
    "1407903586": ["48303", 261],
    "1699754812": ["47071", 1766],
    "1720096019": ["48475", 1887],
    "1952306672": ["48073", 2066],
}
CCNS = {
    "1013068808": "191300",
    "1245275254": "441300",
    "1275796856": "250782",
    "1407903586": "450876",
    "1699754812": "440109",
    "1720096019": "451373",
    "1952306672": "451319",
}
AUDITS = {
    "TX": "ab9d5e510efd04ccc2dfb208971429f1f4989fb6ff2129ce64e9fa1656970eb5",
    "TN": "fb04af43a310ae996bf19a8ee4dc944019203596b69f94cb9835a3bc3750c366",
    "LA": "d49f5fba02245b8e5ec2a6cfe0b410f6e5c059d236f3a458f27e9ad260bd57c9",
    "MS": "66a83e67f8e68669dcf334516580f5bfb20f33219c30ab213d6589cbcdc55ecd",
}
HPT = {
    "440109": "www.hardinmedicalcenter.org",
    "191300": "www.sthph.com",
    "451373": "www.wardmemorial.com",
}
DOCS = {
    "441300": (
        "581737573",
        "https://healthcare.ascension.org/-/media/healthcare/compliance-documents/tennessee/2024-is-ascension-saint-thomas-hickman-hospital-hickman-county.pdf#page=2",
        "Manual hospital tax ID, 2025-28 strategy.",
    ),
    "451319": (
        "751976930",
        "https://apps.irs.gov/pub/epostcard/cor/751976930_202106_990_2022052420130367.pdf#page=1",
        "Manual IRS 2021 legal EIN only. Schedule H says 1026, differs from current CMS and NPPES 2026 street number.",
    ),
}


def validate(n, record, h):
    [a] = [x for x in record["addresses"] if x["address_purpose"] == "LOCATION"]
    name = record["basic"]["organization_name"]
    names = [name] + [
        x["organization_name"]
        for x in record["other_names"]
        if x["type"] == "Doing Business As"
    ]
    require(
        record["number"] == n
        and record["basic"]["status"] == "A"
        and record["enumeration_type"] == "NPI-2"
        and not record["practiceLocations"],
        "Registry",
    )
    require(
        a["postal_code"][:5] == h["ZIP Code"]
        and a["state"] == h["State"]
        and norm(a["city"]) == norm(h["City/Town"]),
        "Location",
    )
    c = h["Facility ID"]
    street = bool(set(street_keys(a["address_1"])) & set(street_keys(h["Address"])))
    phone = norm(a["telephone_number"]) == norm(h["Telephone Number"])
    legal = norm(h["Facility Name"]) in {norm(v) for v in names}
    require(
        street == (c not in {"250782", "450876"})
        and phone == (c != "440109")
        and legal == (c != "450876"),
        "Exceptions changed",
    )
    return {
        "legal": name,
        "names": names,
        "street": street,
        "phone": phone,
        "cms_name": legal,
        "site": a["address_1"],
        "cms_site": h["Address"],
        "kind": h["Hospital Type"],
    }


def tax(c, tin, h):
    if c in HPT:
        host = HPT[c]
        text = (LOCAL / (host + ".txt")).read_text()
        [label] = re.findall(r"(?im)^location-name:\s*(.+)$", text)
        [link] = re.findall(r"(?im)^mrf-url:\s*(.+)$", text)
        require(
            norm(label) == norm(h["Facility Name"])
            and re.search(r"[/=]" + re.escape(tin) + "_", link),
            "MRF declaration",
        )
        return (
            "https://" + host + "/cms-hpt.txt",
            "Exact hospital label and MRF filename. Preserve NPPES vs CMS telephone difference for Hardin.",
        )
    if c in DOCS:
        code, url, note = DOCS[c]
        require(tin == code, "Legal EIN")
        return url, note
    if c == "450876":
        [x] = json.loads((LOCAL / "tx-proof.json").read_bytes())
        require(
            x["taxpayer_number"][1:10] == tin
            and x["taxpayer_name"] == "LUBBOCK HEART HOSPITAL, LLC"
            and x["taxpayer_zip"] == h["ZIP Code"]
            and x["taxpayer_address"] == "4810 N LOOP 289",
            "Texas entity",
        )
        return (
            "https://data.texas.gov/resource/9cir-efmm.json?%24where=taxpayer_name%20like%20%27LUBBOCK%20HEART%25%27&%24limit=10",
            "State taxpayer number positions 2-10 agree. LLC vs LP suffix unresolved. Hospital MRF HEAD returned 404.",
        )
    require(
        c == "250782" and h["Hospital Type"] == "Rural Emergency Hospital",
        "Check rural status",
    )
    return (
        "https://www.cms.gov/medicare/health-safety-standards/certification-compliance/rural-emergency-hospitals",
        "Exclude inpatient. Jackson AVE vs STREET. No tax assertion.",
    )


def run():
    require(
        all(digest(LOCAL / k) == v for k, v in FILES.items())
        and digest(CMS) == PINS[CMS],
        "File drift",
    )
    with CMS.open(encoding="utf-8-sig") as f:
        hospitals = {h["Facility ID"]: h for h in csv.DictReader(f)}
    rows = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "110MB", "temp_directory": ""}
    ) as db:
        for file in sorted(ADMIT.glob("*/audit.json")):
            if digest(file) not in AUDITS.values():
                continue
            a = json.loads(file.read_bytes())
            p = file.parent / "providers.parquet"
            require(
                AUDITS[a["state"]] == digest(file) and digest(p) == a["hashes"][p.name],
                "Provider drift",
            )
            db.execute(
                "create or replace temp table g as select * from read_parquet(?)",
                [str(p)],
            )
            for n, (county, gid) in PICK.items():
                c = CCNS[n]
                h = hospitals[c]
                if h["State"] != a["state"]:
                    continue
                [j] = json.loads((LOCAL / (n + ".json")).read_bytes())["results"]
                x = validate(n, j, h)
                [(npi, name, tin)] = db.execute(
                    "select distinct npi,business_name,tin from g where provider_group_id=?",
                    [gid],
                ).fetchall()
                require(
                    n == npi
                    and name == x["legal"]
                    and re.fullmatch("[0-9]{9}", tin)
                    and n not in rows,
                    "Wrong legal biller",
                )
                url, note = tax(c, tin, h)
                peers = db.execute(
                    "select count(distinct npi) from g where tin=?", [tin]
                ).fetchone()[0]
                rows[n] = {
                    **x,
                    "ccn": c,
                    "county_proposed": county,
                    "group": gid,
                    "source": a["source"],
                    "source_sha": a["digest"],
                    "provider_sha": digest(p),
                    "registry": "https://npiregistry.cms.hhs.gov/api/?version=2.1&number="
                    + n,
                    "tax_or_exclusion": url,
                    "scope": note,
                    "shared_npis_including_self": peers,
                }
    require(set(rows) == set(PICK), "Missing source")
    return {
        "checked": "2026-12-25",
        "files": FILES,
        "cms": CMS_URL,
        "cms_hash": PINS[CMS],
        "audits": AUDITS,
        "hospitals": rows,
        "scope": "Identity only. Source tax type omitted in normalized file. Proposed counties from coordinator. No transfer to other NPIs. No rate, directory or coverage credit.",
    }


if __name__ == "__main__":
    proof = run()
    with (LOCAL / "legal.json").open("x") as f:
        json.dump(proof, f, indent=2, sort_keys=True)
    print(digest(LOCAL / "legal.json"))

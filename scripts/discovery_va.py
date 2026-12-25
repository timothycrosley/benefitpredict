"""Offline review of Oscar's 2027 individual exchange plan grids for VA and IL.

A service area is evidence for review. It does not establish a county listing,
provider participation, an approved premium or a price for a 2027 plan.
"""

import argparse
import hashlib
import html
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import duckdb
import pdfplumber

BROKERS = "https://www.hioscar.com/brokers/plans"
CDN = "https://cdn.sanity.io/files/jnbz686p/hioscar_production/"
FORMS = "https://d3ul0st9g52g6o.cloudfront.net/2027/"
TIC = "https://hioscar-cms-tic-us-east-1.s3.amazonaws.com/oscar/"
INDEX = TIC + "20261201_oscar_index.json"
INDEX_SHA = "6ce6e7e08f07a2ec32a079f2448dfd4a73b21df9699722ab63769cc4d7d7845b"
ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    "VA": {
        "state_name": "Virginia",
        "issuer": "25922",
        "carrier": "Oscar Insurance Company",
        "type": "EPO",
        "grid": "b36d1a6c16136e35200e74e1f5ba8561b6bb7533",
        "network": "cf2f3e8a20bc75d9df546aca6c3f5087f099c3f6",
        "sha": {
            "grid.pdf": "454a999ff257d6e35ea6b4e3c5ca99f8bcfb97f3c8c1cfdad0d7360ae0c4032f",
            "network.pdf": "9f3e34856d1b87fc7514c31dddd5bb9dd264970062af560bac7f78d16911d245",
            "eoc.pdf": "bd50a937ef73de5d01c5b04bd2b56b6c54ec301074bacb494480291f7b2e7fb4",
        },
        "pages": 6,
        "plans": 13,
        "designs": 28,
        "eligibility": "See contract p50 for residence or work in service area and age-based Medicare exclusion. Check exchange and CSR eligibility separately.",
        "area_page": 36,
    },
    "IL": {
        "state_name": "Illinois",
        "issuer": "11574",
        "carrier": "Oscar Health Plan, Inc.",
        "type": "HMO",
        "grid": "8d93efcb40f3c9b9d804e73e761223005ef29fba",
        "network": "921e92c83392d891b629d6a798a09aa7c7d11ea0",
        "sha": {
            "grid.pdf": "ca52fbb38a7809a86cbe43efe8c80987e24219c164a0c989901f713f6be77c4e",
            "network.pdf": "8f942ba2c981052a826aaafd91fc521a26a2086796cd4277bc6f4d966afe7562",
            "eoc.pdf": "93be4c8017db6c15f311812c745f1ce4867e18776498e1d4a0ad13e139c4ec74",
        },
        "pages": 11,
        "plans": 22,
        "designs": 52,
        "eligibility": "See contract p46 for service area residence and Medicare exclusion. Check exchange and CSR eligibility separately.",
        "area_page": 31,
    },
}
# These names must agree with the grid service-area column, the issuer
# network overview and the individual product's medical file in the TiC index.
PRODUCTS = {
    "25922VA001": ("Oscar Virginia", "Individual Virginia", "027"),
    "11574IL001": ("Oscar Chicago Choice", "Individual Illinois Choice", "056"),
    "11574IL002": ("Oscar Chicago Select", "Individual Illinois Select", "042"),
}
SERVICES = (
    "Oscar Virtual Care",
    "PCP",
    "Mental Health Office Visit",
    "Specialist Office Visit",
    "Urgent Care",
    "Emergency Room",
    "Lab Work",
    "X-Ray / Ultrasound",
    "Complex Imaging",
    "Inpatient Facility",
    "Outpatient Facility",
    "Rx Generic Preferred",
    "Rx Generic Non Preferred",
    "Rx Brand Preferred",
    "Rx Brand Non Preferred",
    "Rx Specialty",
)
BASICS = (
    "Deductible (Individual / Family)",
    "Pharmacy Deductible (Individual / Family)",
    "Out-of-Pocket Max (Individual / Family)",
    "HSA Compatible",
    "Service areas",
)
VARIANTS = {"01": "", "04": " CSR 250", "05": " CSR 200", "06": " CSR 150"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def flat(s):
    return " ".join(s.split())


def sbc_links(source, state):
    """Keep base and Silver reduction SBC links, excluding off-exchange and AIAN."""
    links = {}
    ids = set()
    prefix = re.escape(FORMS + state + "/sbc/2027_")
    pattern = (
        rf'href="({prefix}({PROFILES[state]["issuer"]}{state}\d{{7}})(0[1456])\.pdf)"'
    )
    for block in source.split("<h3")[1:]:
        name = html.unescape(block.split("</h3>")[0].split(">")[-1])
        for url, pid, variant in re.findall(pattern, block):
            require(
                name not in links and (pid, variant) not in ids, "Duplicate SBC " + name
            )
            require(
                (variant == "01") == (" CSR " not in name), "Unexpected base/CSR name"
            )
            require(VARIANTS[variant] in name, "CSR level mismatch")
            links[name] = (pid, variant, url)
            ids.add((pid, variant))
    return links


def limits(cell):
    match = re.fullmatch(r"\$([\d,]+)\.00 / \$([\d,]+)\.00", cell)
    require(match, "Unexpected limit " + cell)
    individual, family = [int(v.replace(",", "")) for v in match.groups()]
    require(2 * individual == family, "Check family limit")
    return {"individual_usd": individual, "family_usd": family}


def grid_columns(path, state):
    """Use PDF cell boundaries. Preserve service terms including multiline conditions."""
    with pdfplumber.open(path, pages=range(2, PROFILES[state]["pages"] + 2)) as doc:
        for page in doc.pages:
            # The final unshaded specialty row shares a cell with the footer.
            # Extend the previous row height by one and verify every label.
            table = page.find_table()
            require(table and len(table.rows) == 21, "Grid layout changed")
            _, top, _, bottom = table.rows[-2].bbox
            table = page.extract_table(
                {"explicit_horizontal_lines": [2 * bottom - top]}
            )
            require(
                table[0][0] == state + " | 2027 | On-Exchange Plans"
                and table[2][0] == "The Basics"
                and table[3][0].splitlines() == list(BASICS)
                and table[4][0] == "Prices for Benefits"
                and [row[0] for row in table[5:-1]] == list(SERVICES),
                "Exchange or benefit labels changed",
            )
            for col, heading in enumerate(table[1][1:], 1):
                ded, rx, maximum, hsa, area = table[3][col].splitlines()
                require(hsa in {"Yes", "No"}, "Review HSA designation")
                terms = {row[0]: flat(row[col]) for row in table[5:-1]}
                require(all(terms.values()), "Missing benefit")
                yield {
                    "name": flat(heading),
                    "grid_page": page.page_number,
                    "plan_column": col,
                    "area": area,
                    "deductible": limits(ded),
                    "rx_deductible": rx
                    if rx == "Integrated with Medical"
                    else limits(rx),
                    "out_of_pocket": limits(maximum),
                    "hsa": hsa == "Yes",
                    "terms": terms,
                }


def match_designs(columns, links, filings):
    designs = {}
    for design in columns:
        name = design["name"]
        require(name in links, "Missing exact SBC " + name)
        pid, variant, url = links[name]
        require(
            pid in filings and design["area"] == PRODUCTS[pid[:10]][0],
            "Unknown plan or area",
        )
        key = pid + "-" + variant
        require(key not in designs, "Duplicate design")
        designs[key] = dict(
            design, plan_id=pid, variant=variant, design_id=key, sbc_url=url
        )
    require(len(designs) == len(links), "Incomplete grid")
    for pid, filing in filings.items():
        base = pid + "-01"
        require(base in designs, "Missing standard plan")
        levels = set(VARIANTS) if filing["metal"] == "Silver" else {"01"}
        require(
            levels == {d["variant"] for d in designs.values() if d["plan_id"] == pid},
            "Incomplete variants",
        )
        for level in levels - {"01"}:
            name = designs[pid + "-" + level]["name"].replace(VARIANTS[level], "")
            require(name == designs[base]["name"], "CSR linked to wrong base")
    return designs


def area_counties(text, counties):
    """Treat independent cities separately. E.g. Charles City is a county."""
    match = re.search(
        r"Service Area means the Virginia counties .*?includes the following: ([^.]+)\.",
        flat(text),
    )
    require(match, "Missing Virginia service area")
    lookup = {
        v[0].removesuffix(" County").lower(): fips for fips, v in counties.items()
    }
    names = match[1].replace(", and ", ", ").split(", ")
    require(
        all(name.lower() in lookup for name in names), "Unknown or restricted locality"
    )
    result = [lookup[name.lower()] for name in names]
    require(len(result) == len(set(result)), "Duplicate locality")
    return sorted(result)


def medical_file(index, product):
    require(
        index["reporting_entity_name"] == "oscar"
        and index["last_updated_on"] == "2026-12-01",
        "Index drift",
    )
    _, network, number = PRODUCTS[product]
    prefix = TIC + "negotiated_rates/20261201/oscar/20261201-oscar-"
    found = set()
    for row in index["reporting_structure"]:
        for plan in row["reporting_plans"]:
            if (plan["plan_id"], plan["plan_market_type"], plan["plan_id_type"]) != (
                product,
                "individual",
                "hios",
            ):
                continue
            require(
                plan["plan_name"] == network
                and plan["issuer_name"] == PROFILES[product[5:7]]["carrier"],
                "TiC label mismatch",
            )
            found.update(
                f["location"]
                for f in row.get("in_network_files", [])
                if f["location"].startswith(prefix)
            )
    require(found == {prefix + number + "-in-network.json"}, "Ambiguous medical files")
    return {
        "network": network,
        "file_number": number,
        "url": found.pop(),
        "basis": "December 2026 product only",
    }


def comparison(db, state, path, eoc, counties):
    if state == "VA":
        meta = json.loads((path / "metadata.json").read_bytes())
        files = ("plans.parquet", "footprints.parquet", "candidates.parquet")
        for name in files:
            require(sha(path / name) == meta["files"][name], "VA review drift")
        filings = {
            pid: {"name": name, "metal": metal}
            for pid, name, metal in db.execute(
                "select plan_id,name,metal from read_parquet(?) where issuer='25922'",
                [str(path / files[0])],
            ).fetchall()
        }
        areas = area_counties(eoc, counties)
        intended = db.execute(
            "select county,zip_limits from read_parquet(?) where issuer='25922' order by county",
            [str(path / files[1])],
        ).fetchall()
        require(
            len(areas) == 37 and intended == [(f, []) for f in areas],
            "Check SCC or ZIP disagreement",
        )
        previous = set(
            db.execute(
                "select plan_id,county from read_parquet(?) where state='VA' and year=2027 and issuer='25922'",
                [str(path / files[2])],
            ).fetchall()
        )
        pairs = {(pid, county) for pid in filings for county in areas}
        require(previous <= pairs, "Unexpected earlier VA overlap")
        basis = "Oscar's common on-exchange contract, corroborated by SCC intended issuer areas"
        evidence = {
            "SCC_intent": {
                k: v
                for k, v in meta["inputs"].items()
                if k.startswith("https://www.scc.virginia.gov/")
            }
        }
    else:
        files = ("catalog.json", "initial_rates.parquet", "audit.json")
        meta = json.loads((path / files[2]).read_bytes())
        filings = {
            pid: p
            for pid, p in json.loads((path / files[0]).read_bytes()).items()
            if pid.startswith("11574IL")
        }
        # Illinois EOC defines the service area without enumerating counties.
        # Use only rating-area keys from the initial filing for review leads.
        require(
            meta["decisions"]["ohin-134953841"]["average_changed"], "Review approval"
        )
        rates = set(
            db.execute(
                """select distinct hios_id,area from read_parquet(?)
            where hios_id like '11574IL%' and basis='initial_filing' and year(effective)=2027""",
                [str(path / files[1])],
            ).fetchall()
        )
        require(
            rates
            == {
                (pid, area)
                for pid in filings
                for area in ("1234" if pid.startswith("11574IL001") else "1")
            },
            "IL rating area drift",
        )
        footprint = {"17031", "17043", "17089", "17093", "17097", "17197"}
        pairs = {
            (pid, fips)
            for pid, area in rates
            for fips in footprint
            if counties[fips][1] == area
        }
        require(len(pairs) == 77, "Check IDOI county mapping")
        previous = None
        basis = "IL initial rating areas intersected with IDOI analysis p7 issuer footprint only"
        evidence = {
            name: meta["sources"][name]
            for name in (
                "analysis.pdf",
                "ohin-134953841.zip",
                "py2027-aca-approval-letter-ohin-134953841.pdf",
            )
        }
    return (
        filings,
        pairs,
        previous,
        basis,
        evidence,
        {name: sha(path / name) for name in files},
    )


def review(state, raw, prior, retrieved):
    spec = PROFILES[state]
    folder = raw if state == "VA" else raw / "il"
    urls = {
        "grid.pdf": CDN + spec["grid"] + ".pdf",
        "network.pdf": CDN + spec["network"] + ".pdf",
        "forms.html": "https://www.hioscar.com/forms/2027/" + state.lower(),
        "eoc.pdf": FORMS + state + "/eoc/" + state + "_IVLStandard_OnEx_2027.pdf",
        "oscar.html": BROKERS,
        "index.json": INDEX,
    }
    sources = {
        name: {
            "url": url,
            "retrieved": retrieved.isoformat(),
            "sha256": sha(
                (raw if name in ("oscar.html", "index.json") else folder) / name
            ),
        }
        for name, url in urls.items()
    }
    for name, digest in {**spec["sha"], "index.json": INDEX_SHA}.items():
        require(sources[name]["sha256"] == digest, "Review changed source " + name)
    broker = (raw / "oscar.html").read_text()
    forms = (folder / "forms.html").read_text()
    for label, doc in (
        ("Plan Grid (+CSRs)", "grid.pdf"),
        ("Network Overview", "network.pdf"),
    ):
        title = "2027 " + label + ": " + spec["state_name"]
        require(
            (title, urls[doc])
            in re.findall('<h3[^>]*>(2027 [^<]*)</h3>.*?<a href="([^"]+)"', broker),
            "Check linked broker document",
        )
    require('href="' + urls["eoc.pdf"] + '"' in forms, "Missing exchange contract")
    pages = subprocess.check_output(
        ["pdftotext", "-layout", folder / "eoc.pdf", "-"], text=True
    ).split("\f")
    require(
        "Effective Date: January 1, 2027" in pages[0]
        and f"OSC-{state}-IVL-EOC-2027-HIX" in pages[0],
        "Contract year or scope changed",
    )
    county_path = ROOT / "site/us/data" / (state + ".json")
    counties = json.loads(county_path.read_bytes())
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "96MB", "max_temp_directory_size": "0GB"}
    ) as db:
        filings, pairs, previous, basis, evidence, inputs = comparison(
            db, state, prior, pages[spec["area_page"] - 1], counties
        )
    designs = match_designs(
        grid_columns(folder / "grid.pdf", state), sbc_links(forms, state), filings
    )
    require(
        len(designs) == spec["designs"] and len(filings) == spec["plans"],
        "Plan universe drift",
    )
    index = json.loads((raw / "index.json").read_bytes())
    products = {
        prod: medical_file(index, prod)
        for prod in sorted({pid[:10] for pid in filings})
    }
    plans = {}
    for pid, filing in sorted(filings.items()):
        base = designs[pid + "-01"]
        plans[pid] = {
            "plan_id": pid,
            "product": pid[:10],
            "name": base["name"],
            "filing_name": filing["name"],
            "name_conflict": base["name"] != filing["name"],
            "metal": filing["metal"],
            "area": base["area"],
            "design_ids": sorted(k for k, v in designs.items() if v["plan_id"] == pid),
        }
    leads = [
        {
            "state": state,
            "year": 2027,
            "plan_id": pid,
            "county": fips,
            "county_name": counties[fips][0],
            "area": plans[pid]["area"],
            "zip_limits": None,
            "basis": basis,
            "previous_review": (pid, fips) in previous
            if previous is not None
            else None,
            "exchange_listing_verified": False,
            "premium_ready": False,
        }
        for pid, fips in sorted(pairs)
    ]
    return {
        "private": True,
        "state": state,
        "year": 2027,
        "effective": "2027-01-01",
        "issuer": spec["issuer"],
        "carrier": spec["carrier"],
        "type": spec["type"],
        "market": "individual on-exchange",
        "eligibility": spec["eligibility"],
        "contract_area_page": spec["area_page"],
        "limitations": [
            "No exchange plan-by-county or ZIP availability verification. Null ZIP limits mean unverified.",
            "Plan grid summary only. Check the SBC before relying on any condition-specific cost or reduction.",
            "SBC URLs identify designs. AIAN and off-exchange variants omitted. No premium values extracted.",
            "Product-level historical TiC evidence only. No verification of participating providers or negotiated prices.",
        ],
        "sources": sources,
        "prior_review": {"path": str(prior), "files": inputs, "evidence": evidence},
        "county_lookup_sha256": sha(county_path),
        "products": products,
        "plans": plans,
        "designs": designs,
        "leads": leads,
        "counts": {
            "plans": len(plans),
            "designs": len(designs),
            "name_conflicts": sum(p["name_conflict"] for p in plans.values()),
            "counties": len({f for _, f in pairs}),
            "county_leads": len(pairs),
            "previous_review_leads": len(previous) if previous is not None else None,
            "additional_review_leads": len(pairs - previous)
            if previous is not None
            else None,
            "verified_offerings": 0,
            "premiums": 0,
            "new_prices": 0,
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("state", choices=PROFILES)
    p.add_argument("raw", type=Path)
    p.add_argument("prior", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--retrieved", type=date.fromisoformat, required=True)
    args = p.parse_args()
    require(
        args.output.resolve().is_relative_to((ROOT / "build").resolve()),
        "Use the ignored build directory",
    )
    result = review(args.state, args.raw, args.prior, args.retrieved)
    with args.output.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(args.state, result["counts"], sha(args.output))


if __name__ == "__main__":
    main()

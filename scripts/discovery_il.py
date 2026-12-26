"""Offline, private 2027 Illinois filing geography audit. No publication or downloads."""

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from hashlib import file_digest, sha256
from pathlib import Path
from zipfile import ZipFile

import duckdb

RAW = Path("/mnt/benefitpredict/raw/national-coverage/il2027")
IL = Path("/mnt/benefitpredict/staging/national-coverage/il2027-c4nqcpak")
BCBS = IL.parent / "il-bcbs-92x334ku"
REVIEW = Path("build/discovery-il")
FILING = {
    "United": "uhlc-134951297",
    "MercyCare": "mcin-134909414",
    "Celtic": "ceco-134907559",
    "HCSC": "ilcp-134960138",
    "Oscar": "ohin-134953841",
}
ISSUER = {
    "42529": "United",
    "54322": "MercyCare",
    "27833": "Celtic",
    "36096": "HCSC",
    "11574": "Oscar",
}
PINS = {
    "catalog.json": "a19ab05ca005b379b81fc72f59fe11d4f51d83e6a269e2363a1a815fcffd1356",
    "initial_rates.parquet": "fa4a3450e06a09c59b5d71eaba351f16e43d4931e5fb4306920537c50943a264",
    "references.json": "f93941ecab9ef4c19683ea09182d192f02013cb5acc7e3c93cd565f600a69469",
    "sbc.json": "f85291a67323d459a699aac9f5ce19d1de236f1d2ca4317e8caf923c2daad993",
}
# Top of each ten-plan band, independently read from IDOI p.10. No ZIPs inferred.
BANDS = {
    10: "Bureau, Brown, Carroll, Champaign, Clark, Coles, Crawford, Cumberland, De Witt, Douglas, Edgar, Ford, Fulton, Hancock, Iroquois, Jackson, Jo Daviess, Knox, LaSalle, Lawrence, Lee, Livingston, Massac, McDonough, McLean, Moultrie, Piatt, Putnam, Richland, Schuyler, Union, Vermilion, Wabash, Warren, Williamson",
    20: "Boone, DeKalb, Marshall, Ogle, Peoria, Stark, Stephenson, Tazewell, Winnebago, Woodford",
    30: "Adams, Alexander, Cass, Christian, Clay, Edwards, Fayette, Franklin, Gallatin, Grundy, Hamilton, Hardin, Henderson, Henry, Jasper, Jefferson, Johnson, Logan, Macon, Marion, Mason, Menard, Mercer, Morgan, Perry, Pike, Pope, Pulaski, Rock Island, Saline, Sangamon, Scott, Shelby, Wayne, White, Whiteside",
    40: "Bond, Calhoun, Clinton, Effingham, Greene, Jersey, Macoupin, Madison, McHenry, Monroe, Montgomery, Randolph, St. Clair, Washington",
    60: "Kankakee, Kendall",
    70: "Lake, Will",
    80: "DuPage, Kane",
    90: "Cook",
}
WEB = {
    "agency.html": (
        "https://ilhealthagents.com/carriers/bluecross-blueshield-illinois/2027-plans/",
        "56ce4feeaec2033285f9dc7e2536d4a4591008fa9e1fbd4cbefee3c5aa14d47e",
    ),
    "blue.html": (
        "https://www.bcbsil.com/individual-family-health-insurance/compare-plans",
        "d622263a5d1f15a42e0b2503890509e5c6f04e64779c6253edd56747c97ad551",
    ),
    "exchange.html": (
        "https://getcovered.illinois.gov/plans-and-cost/2027-plan-changes.html",
        "35cb2002b4c48fe8fa65214f2143f433698627d8296b4d12a0eb50056fbf75da",
    ),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pin(path, expected):
    require(
        sha256(path.read_bytes()).hexdigest() == expected,
        f"Review changed input {path}",
    )
    return path


def read(path):
    return json.loads(path.read_bytes())


def pdf_page(path, page):
    if path.suffix == ".zip":
        with ZipFile(path) as archive:
            code = path.stem.upper()
            body = archive.read(f"{code}/{code}.pdf")
    else:
        body = path.read_bytes()
    return subprocess.check_output(
        ["pdftotext", "-f", str(page), "-l", str(page), "-layout", "-", "-"], input=body
    ).decode()


def names(s):
    seq = s.replace(", and ", ", ").replace(" and ", ", ").strip().split(", ")
    require(len(seq) == len(set(seq)) and all(seq), "Duplicate or missing county name")
    return set(seq)


def footprints(counties):
    # IDOI p.7 has a missing comma in the Oscar list and a right-aligned map legend.
    text = pdf_page(RAW / "analysis.pdf", 7)
    norm = " ".join(line[:92].strip() for line in text.splitlines())
    norm = " ".join(norm.split()).replace("DuPage Kane", "DuPage, Kane")
    by_issuer = {"HCSC": set(counties)}
    for issuer in ("Celtic", "MercyCare", "Oscar", "United"):
        (s,) = re.findall(issuer + r" – (.*?)(?:\. |[.]$)(?=•|$)", norm)
        by_issuer[issuer] = names(s)
    require(
        {k: len(v) for k, v in by_issuer.items()}
        == {"United": 31, "MercyCare": 4, "Celtic": 46, "Oscar": 6, "HCSC": 102},
        "IDOI county list",
    )
    require(set.union(*by_issuer.values()) == set(counties), "Unknown county")

    def filing(issuer, page):
        return " ".join(pdf_page(RAW / (FILING[issuer] + ".zip"), page).split())

    require(
        "All plans will be available in the entire service area."
        in filing("United", 23),
        "UHC all-plan statement",
    )
    area = filing("United", 44).split("counties: ")[1].split(" Rate Change Summary:")[0]
    require(names(area) == by_issuer["United"], "UHC service area")
    mercy = filing("MercyCare", 11)
    area = mercy.split("All plans will be sold only in ")[1].split(" counties,")[0]
    require(names(area) == by_issuer["MercyCare"], "MercyCare service area")
    require(
        "MercyCare will offer plans in Stephenson county"
        in (REVIEW / "exchange.html").read_text(),
        "MercyCare expansion",
    )
    amb = read(
        pin(
            Path("site/us/standards/IL2027.json"),
            "af5d55345bb6a43de77a1283049dd235f1c5140ae5a77d80d0542fbe41db1760",
        )
    )
    require(
        {c for c, (fips, _) in counties.items() if amb["counties"][fips]["ambetter"]}
        == by_issuer["Celtic"],
        "Ambetter map",
    )

    # Broker lists are secondary evidence. Do not adopt off-exchange plan counts.
    source = (REVIEW / "agency.html").read_text()
    for network, code, size in (
        ("Blue Precision", "bp", 18),
        ("BlueCare Direct", "bcd", 4),
        ("MyBlue Plus", "mbp", 5),
    ):
        (area,) = re.findall(
            rf'{size} counties: ([^<]+)[.]</p>\s*<p [^>]+><a href="#b27-t-{code}"',
            source,
        )
        by_issuer[network] = names(area)
        require(
            len(by_issuer[network]) == size and by_issuer[network] <= set(counties),
            network,
        )
    blue = (REVIEW / "blue.html").read_text()
    require(
        "Cook, Dupage, Kane, Kankakee and Lake Counties" in blue,
        "Check BlueCare Direct Kankakee conflict",
    )
    require("Cook, DuPage, Kane, Kankakee, and Will Counties" in blue, "MyBlue Plus")
    by_issuer["Blue Choice Preferred"] = set(counties)
    return by_issuer, mercy


def project(areas, footprint, counties):
    selected = {
        fips: area
        for county, (fips, area) in counties.items()
        if county in footprint and area in areas
    }
    require(set(selected.values()) == set(areas), "Rate area lacks a matching county")
    return selected


def validate_bands(counties, counts):
    bands = {}
    for high, group in BANDS.items():
        for name in names(group):
            fips = counties[name][0]
            require(
                fips not in bands and high - 9 <= counts[fips] <= high,
                (name, counts[fips], high),
            )
            bands[fips] = [high - 9, high]
    require(len(bands) == 102 and bands.keys() == counts.keys(), "County band coverage")
    return bands


def schedules():
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "128MB", "max_temp_directory_size": "0GB"}
    ) as db:
        rows = db.execute(
            """select hios_id,area,source_id,count(*),count(distinct age_band),
                            max(monthly_cents) filter(age_band='21')
                            from read_parquet(?) where basis='initial_filing'
                            and effective=date '2027-01-01' and expires=date '2027-12-31'
                            group by all order by 1,2""",
            [str(IL / "initial_rates.parquet")],
        ).fetchall()
    result = defaultdict(dict)
    for pid, area, source, n, ages, rate in rows:
        require(
            n == ages == 51
            and rate > 0
            and area not in result[pid]
            and source == FILING[ISSUER[pid[:5]]],
            pid,
        )
        result[pid][area] = rate
    require(len(rows) == 517 and len(result) == 263, "Plan-area totals")
    return result


def build():
    audit = read(
        pin(
            IL / "audit.json",
            "cd50a23bebbec8921d21a5956d078099de4f30a7a13f48041694860a45f8a3e9",
        )
    )
    blue = read(
        pin(
            BCBS / "audit.json",
            "b4738d62168c372f57211b0be69b92a16e904cf296182b1864119c42f4fe814b",
        )
    )
    for name, pinned in PINS.items():
        pin(IL / name, pinned)
    for name, pinned in blue["files"].items():
        pin(BCBS / name, pinned)
    for name, (_, pinned) in WEB.items():
        pin(REVIEW / name, pinned)
    for file in ["analysis.pdf", *(k + ".zip" for k in FILING.values())]:
        pin(RAW / file, audit["sources"][file]["sha256"])
    geo = read(
        pin(Path("site/us/data/IL.json"), audit["inputs"]["site/us/data/IL.json"])
    )
    counties = {
        name.removesuffix(" County"): (k, area) for k, (name, area, _) in geo.items()
    }
    footprints_by_network, mercy = footprints(counties)
    plans = read(IL / "catalog.json")
    rates = schedules()
    require(plans.keys() == rates.keys(), "Catalog and schedules disagree")
    prior = {(r["hios_id"], r["county"]) for r in read(BCBS / "county_leads.json")}
    designs = {r["hios_id"]: r for r in read(BCBS / "filings.json")}
    benefits = {r["sbc"]: r for r in read(BCBS / "benefits.json")}
    celtic = read(IL / "sbc.json")
    links = {}
    identifiers = {}
    offers = defaultdict(list)
    for pid, plan in sorted(plans.items()):
        carrier = ISSUER[pid[:5]]
        require(
            re.fullmatch(r"\d{5}IL\d{7}", pid)
            and plan["hios_id"] == pid
            and plan["year"] == "2027"
            and plan["state"] == "IL",
            pid,
        )
        area_by_id = rates[pid]
        footprint = carrier
        sbc = None
        directory = []
        basis = "rating area intersected with issuer counties"
        if carrier == "HCSC":
            (footprint,) = [
                s
                for s in (
                    "Blue Choice Preferred",
                    "Blue Precision",
                    "BlueCare Direct",
                    "MyBlue Plus",
                )
                if plan["name"].startswith(s)
            ]
            design = designs[pid]
            require(
                design["name"] == plan["name"] and set(area_by_id) == {design["area"]},
                "HCSC design linkage",
            )
            sbc = design["base_sbc"]
            directory = benefits[sbc]["directory_links"]
            basis = (
                "rating area and carrier design scope"
                if design["type"] != "HMO"
                else "rating area and broker network counties"
            )
        elif carrier == "MercyCare":
            require(
                pid in mercy and plan["name"] in mercy, "MercyCare on-exchange plan"
            )
            basis = "issuer all-plan statement, MCIN p.11"
        elif carrier == "United":
            basis = "issuer all-plan statement, UHLC pp.23 and 44"
        elif carrier == "Celtic":
            sbc = celtic[pid][pid + "-01"]
        selected = project(area_by_id, footprints_by_network[footprint], counties)
        if carrier in ("United", "MercyCare"):
            require(
                len(selected) == len(footprints_by_network[carrier]),
                "Incomplete all-plan service area",
            )
        identifiers[pid] = {
            "issuer": pid[:5],
            "carrier": carrier,
            "company": plan["company"],
            "name": plan["name"],
            "metal": plan["metal"],
            "product": pid[:10],
            "submission": plan["submission"],
            "filing": FILING[carrier],
            "network_name": footprint if carrier == "HCSC" else None,
            "network_id": None,
            "base_sbc": sbc,
            "directory": directory,
            "basis": basis,
            "confidence": "issuer filing"
            if carrier in ("United", "MercyCare")
            else "inferred",
            "scope_key": footprint,
            "filed_areas": sorted(area_by_id, key=int),
        }
        for fips, area in sorted(selected.items()):
            row = {
                "county": fips,
                "hios_id": pid,
                "area": area,
                "zip_verified": False,
                "existing_hcsc_lead": (pid, fips) in prior,
                "minimum_page": None,
            }
            links[pid, fips] = row
            offers[fips, plan["metal"]].append((area_by_id[area], pid))
    require(len(prior) == 846 and prior <= links.keys(), "Previous HCSC candidates")
    totals = Counter(c for _, c in links)
    bands = validate_bands(counties, totals)
    checks = Counter()
    for ref in read(IL / "references.json"):
        if ref["page"] == 18:
            continue
        fips = ref["county"]
        options = offers[fips, ref["metal"]]
        low = min(price for price, _ in options)
        ids = sorted(pid for price, pid in options if price == low)
        if ref["exact_ids"]:
            (pid,) = ref["exact_ids"]
            require(
                (pid, fips) in links
                and identifiers[pid]["carrier"] == ref["issuer"]
                and rates[pid][ref["area"]] == ref["monthly_cents"],
                "Minimum join failed",
            )
            links[pid, fips]["minimum_page"] = ref["page"]
            checks[
                "exact_at_minimum"
                if low == ref["monthly_cents"] and ids == [pid]
                else "other_initial_rate_lower_or_tied"
            ] += 1
        else:
            require(ref["issuer"] == "Oscar", "Unresolved non-Oscar reference")
            checks["unmatched_oscar"] += 1
    require(
        checks == {"exact_at_minimum": 297, "unmatched_oscar": 9}, "Minimum table size"
    )
    return {
        "state": "IL",
        "plan_year": 2027,
        "effective": "2027-01-01",
        "expires": "2027-12-31",
        "market": "individual exchange filing candidates",
        "reviewed_on": "2026-12-25",
        "limitations": [
            "All rows are county leads. No final service-area or ZIP file. No premium or provider linkage approved.",
            "Oscar approval changed. Do not use initial schedules as final amounts.",
            "Celtic initial summary omits Cook. Final decision p.2, IDOI analysis p.7, carrier map and 12 area-1 schedules include it.",
            "BlueCare Direct lists Kankakee on issuer site but has no matching area-4 HIOS filing. Excluded.",
            "UHC navigator describes EPO while the state filing uses HMO. Do not infer a network ID.",
        ],
        "sources": audit["sources"]
        | {
            k: {"url": u, "sha256": h, "retrieved": "2026-12-25"}
            for k, (u, h) in WEB.items()
        }
        | {
            "hcsc": blue["issuer_sources"],
            "ambetter_map": {
                "url": "https://www.ambetterhealth.com/en/il/health-plans/coverage-map/",
                "via": "site/us/standards/IL2027.json",
            },
            "uhc_navigators": {
                "url": "https://www.uhc.com/individuals-families/aca-marketplace/aca-plan-navigators-assisters",
                "reviewed": "2026-12-25",
                "use": "web review of HMO/EPO label discrepancy only",
            },
            "mercycare_sbc": {
                "url": "https://www.mercycarehealthplans.com/plans/marketplace-individual-family-plans/illinois-marketplace-plans/",
                "reviewed": "2026-12-25",
                "use": "web review of plan IDs and counties only",
            },
        },
        "local_inputs": PINS | {"bcbs": blue["files"], "sites": audit["inputs"]},
        "plans": identifiers,
        "counties": {
            k: {
                "name": v[0],
                "area": v[1],
                "idoi_plan_band": bands[k],
                "candidate_count": totals[k],
            }
            for k, v in sorted(geo.items())
        },
        "scopes": {
            k: sorted(counties[c][0] for c in v)
            for k, v in footprints_by_network.items()
        },
        "summary": {
            "plans": len(plans),
            "county_candidates": len(links),
            "verified_zip_count": 0,
            "integrated_price_gain": 0,
            "existing_hcsc_leads": len(prior),
            "county_band_matches": len(bands),
            "minimum_checks": dict(checks),
            "by_scope": dict(Counter(identifiers[p]["scope_key"] for p, _ in links)),
        },
        "links": list(links.values()),
    }


def rbis_check(data, plan_rows, area_rows):
    plans = data["plans"]
    seen = {}
    names_changed = []
    for row in plan_rows:
        pid = row["hios_id"]
        require(
            pid in plans
            and pid not in seen
            and row["issuer"] == pid[:5]
            and row["state"] == "IL"
            and row["year"] == "2027"
            and row["product"] == pid[:10]
            and re.fullmatch("ILS[0-9]{3}", row["service_area"])
            and re.fullmatch("ILN[0-9]{3}", row["network"])
            and row["exchange"] == "Both"
            and row["published"] == "Yes"
            and row["validation"]
            in ("Published", "System Validated", "Issuer Validated")
            and row["effective"] == "2027-01-01"
            and row["expiration"] == "2027-12-31"
            and row["metal"].removeprefix("Expanded ") == plans[pid]["metal"],
            "Mismatched or duplicate RBIS plan",
        )
        seen[pid] = row
        if row["name"] != plans[pid]["name"]:
            names_changed.append(pid)
    require(seen.keys() == plans.keys(), "Missing RBIS plan")
    keys = {(r["hios_id"], r["county"]): r["area"] for r in data["links"]}
    checked = set()
    for row in area_rows:
        pid = row["hios_id"]
        key = pid, row["county"]
        require(
            key in keys
            and key not in checked
            and keys[key] == row["rating_area"]
            and all(
                row[k] == seen[pid][k]
                for k in ("state", "year", "issuer", "network", "service_area")
            ),
            "RBIS geography drift",
        )
        require(
            row["partial"] == "0" and not row["zips"],
            "Review partial county or ZIP evidence",
        )
        checked.add(key)
    require(checked == keys.keys(), "Missing RBIS counties")
    for item in data["links"]:
        item["cms_preliminary_partial_county"] = False
    for pid, row in seen.items():
        plan = plans[pid]
        plan.update(
            network_id=row["network"],
            service_area_id=row["service_area"],
            rbis={
                k: row[k]
                for k in (
                    "name",
                    "metal",
                    "plan_type",
                    "exchange",
                    "validation",
                    "published",
                    "effective",
                    "expiration",
                )
            },
        )
    return {
        "matched_counties": len(checked),
        "matched_plans": len(seen),
        "issuer_scoped_networks": len(
            {(r["issuer"], r["network"]) for r in seen.values()}
        ),
        "issuer_scoped_service_areas": len(
            {(r["issuer"], r["service_area"]) for r in seen.values()}
        ),
        "partial": 0,
        "name_differences": sorted(names_changed),
    }


def minima(plans, links, prices, refs, factors):
    # A diagnostic only. Do not infer exchange credit eligibility from URR factors.
    offers = defaultdict(list)
    for item in links:
        pid = item["hios_id"]
        cents = prices[pid, item["area"]]
        require(cents > 0, "Nonpositive premium")
        offers[item["county"], plans[pid]["metal"]].append((cents, pid))
    outcomes = Counter()
    details = []
    for ref in refs:
        key = ref["county"], ref["metal"]
        target = ref["monthly_cents"]
        pool = sorted(offers[key])
        if ref["page"] == 18:
            gross = []
            for cents, pid in pool:
                factor = Decimal(factors[pid])
                require(1 <= factor < 2, "Non-EHB factor range")
                adjusted = int(
                    (cents * (2 - factor)).to_integral_value(rounding=ROUND_HALF_UP)
                )
                gross.append((adjusted, pid))
            values = sorted(gross)
            candidates = [
                pid
                for v, pid in values
                if v == target and plans[pid]["carrier"] == ref["issuer"]
            ]
            status = "benchmark_unmatched"
            if len(candidates) == 1:
                status = (
                    "benchmark_adjusted_rank_2"
                    if values[1][0] == target
                    else "benchmark_match_other_rank"
                )
        else:
            low = pool[0][0]
            candidates = [pid for cents, pid in pool if cents == low]
            status = (
                "minimum_match"
                if low == target
                and len(candidates) == 1
                and plans[candidates[0]]["carrier"] == ref["issuer"]
                else "minimum_unresolved"
            )
        outcomes[status] += 1
        details.append(
            {
                "county": key[0],
                "metal": key[1],
                "page": ref["page"],
                "reported_cents": target,
                "status": status,
                "candidate_ids": candidates,
                "initial_reference_retained": ref["retained"],
            }
        )
    return dict(outcomes), details


def compare_prices(data, rows, initial, alternate_issuer="27833"):
    planned = {}
    for row in rows:
        key = row["hios_id"], row["area"], row["age_band"]
        require(
            key not in planned and key in initial and row["state"] == "IL",
            "Unexpected or duplicate RBIS rate",
        )
        planned[key] = (
            int(row["monthly_cents"]),
            int(row["tobacco_monthly_cents"]) if row["tobacco_monthly_cents"] else None,
            row["tobacco_rule"],
        )
    alternate = {k: v for k, v in initial.items() if k[0][:5] == alternate_issuer}
    require(
        set(initial) - set(planned) == set(alternate),
        "CMS gaps differ from reviewed Celtic filing",
    )
    require(
        all(
            v > 0 and t is None and rule == "No Preference"
            for v, t, rule in alternate.values()
        ),
        "Celtic rating basis",
    )
    diffs = Counter()
    for key, rate in planned.items():
        if initial[key] != rate:
            diffs[data["plans"][key[0]]["carrier"]] += 1
    for pid, plan in data["plans"].items():
        plan["rate_basis"] = (
            "initial_celtic" if pid[:5] == alternate_issuer else "preliminary_cms"
        )
    age21 = {
        (p, a): value[0]
        for (p, a, age), value in (planned | alternate).items()
        if age == "21"
    }
    return {
        "cms_age_rows_checked": len(planned),
        "cms_changes_from_initial": dict(diffs),
        "celtic_initial_age_rows": len(alternate),
        "celtic_county_candidates": sum(
            1 for r in data["links"] if r["hios_id"][:5] == alternate_issuer
        ),
    }, age21


def check_celtic(data):
    # The final decision supplies issuer geography and summary changes, not a replacement workbook.
    filename = "py2027-aca-approval-letter-ceco-134907559.pdf"
    raw = pin(RAW / filename, data["sources"][filename]["sha256"])
    text = " ".join(pdf_page(raw, 2).split())
    require(
        "CECO-134907559" in text and text.count("9.2% (3.7%, 11.5%)") == 2,
        "Celtic final decision",
    )
    area = text.split("Description of Service Areas ")[1].split(" Rate Change Summary")[
        0
    ]
    require(
        names(area.replace("Saint Clair", "St. Clair"))
        == {
            data["counties"][k]["name"].removesuffix(" County")
            for k in data["scopes"]["Celtic"]
        },
        "Celtic final county list",
    )
    path = IL.parent / "il-urr-l3l6yufg/audit.json"
    digest = "a5f75bf3bf1f7752de01cdd3b6c857c12576bb5df10e66291a6e75c47ef7c40c"
    prior = read(pin(path, digest))
    data["local_inputs"][str(path)] = digest
    check = prior["initial_comparison"]["Celtic"]
    require(
        check["schedules"] == check["within_two_cents"] == 116
        and prior["prior_inputs"]["initial_rates.parquet"]
        == PINS["initial_rates.parquet"],
        "Celtic CMS URR diagnostic",
    )
    return check


def cross_check(data, rbis, prices=None):
    def il_csv(path):
        manifest = read(path.parent / "manifest.json")
        require(
            manifest["sha256"] == data["sources"]["rbis"]["sha256"],
            "Unexpected CMS release",
        )
        expected = (
            manifest["rates_sha256"] if path == prices else manifest["files"][path.name]
        )
        with path.open("rb") as f:
            require(
                file_digest(f, "sha256").hexdigest() == expected, f"Drift in {path}"
            )
        data["local_inputs"][str(path)] = expected
        with path.open(encoding="utf-8-sig", newline="") as f:
            yield from (r for r in csv.DictReader(f) if r["state"] == "IL")

    data["sources"]["rbis"] = {
        "url": "https://downloads.cms.gov/files/2026-10-20-synthesis.zip",
        "sha256": "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887",
        "retrieved": "2026-12-25",
        "status": "Q1 2027 preliminary CMS Plan Finder",
    }
    data["summary"]["rbis"] = rbis_check(
        data, il_csv(rbis / "plans.csv"), il_csv(rbis / "offerings.csv")
    )
    # Independent Oscar contract review. Preserve filing names even where the carrier updated its labels.
    op = Path("build/discovery-va/illinois.json")
    osh = "67a711a1a396c6dc7c6a6beae52af60f8486283ae80fa70ffba5e5b9d2bf20d3"
    oscar = read(pin(op, osh))
    data["local_inputs"][str(op)] = osh
    require(
        {(r["plan_id"], r["county"]) for r in oscar["leads"]}
        == {
            (r["hios_id"], r["county"])
            for r in data["links"]
            if r["hios_id"].startswith("11574IL")
        },
        "Oscar county links",
    )
    for pid, grid in oscar["plans"].items():
        p = data["plans"][pid]
        require(
            p["rbis"]["name"].casefold() == grid["name"].casefold()
            and p["metal"] == grid["metal"],
            "Oscar grid mismatch",
        )
        p["network_name"] = grid["area"]
        p["design_ids"] = grid["design_ids"]
        p["base_sbc"] = oscar["designs"][pid + "-01"]["sbc_url"]
    data["summary"]["rbis"]["oscar_carrier_name_matches"] = len(oscar["plans"])
    if prices:
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "128MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db:
            rows = db.execute(
                "select hios_id,area,age_band,monthly_cents,tobacco_monthly_cents,tobacco_rule from read_parquet(?)",
                [str(IL / "initial_rates.parquet")],
            ).fetchall()
        initial = {(p, a, age): (v, t, r) for p, a, age, v, t, r in rows}
        report, age21 = compare_prices(data, il_csv(prices), initial)
        report["celtic_initial_urr_comparison"] = check_celtic(data)
        require(
            report["cms_age_rows_checked"] == 20451
            and report["celtic_initial_age_rows"] == 5916
            and len(age21) == 517
            and report["cms_changes_from_initial"] == {"Oscar": 2805},
            "Review changes to rate schedules",
        )
        factors = read(
            pin(
                IL / "non_ehb_factors.json",
                "2f2dd76597e5db75d0005fadbdafa5d5478c86ed4c91de1d7042ee528e77c79c",
            )
        )
        report["age21"], data["combined_diagnostic"] = minima(
            data["plans"], data["links"], age21, read(IL / "references.json"), factors
        )
        require(
            report["age21"].get("minimum_match") == 306,
            "Review Illinois county minimum discrepancy",
        )
        data["summary"]["preliminary_premiums"] = report
        data["limitations"].append(
            "All Celtic rates are initial. Gross minima combine preliminary CMS and initial Celtic amounts. Page 18 benchmark amounts are diagnostic only. No tax credit calculation."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument(
        "--rbis", type=Path, help="CMS metadata folder produced by discovery_ky"
    )
    parser.add_argument(
        "--prices", type=Path, help="Preliminary rates.csv from discovery_rates"
    )
    args = parser.parse_args()
    if args.prices and not args.rbis:
        parser.error("--prices requires --rbis")
    data = build()
    if args.rbis:
        cross_check(data, args.rbis, args.prices)
    json.dump(
        data["summary"] if args.summary else data,
        sys.stdout,
        sort_keys=True,
        separators=(",", ":"),
    )
    print()

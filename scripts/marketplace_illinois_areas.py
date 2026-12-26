"""Cross-check 2027 Illinois HIOS geography with issuer and regulator evidence."""

import csv
import json
import re
import tempfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_illinois import SITE, digest, pdf, report
from scripts.marketplace_kentucky import unique, urr
from scripts.marketplace_kentucky_anthem import AREAS, PINS
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/national-coverage"
CACHE = RAW / "il2027-geography"
STATE = RAW / "il2027"
PRIOR = ROOT / "staging/national-coverage/il2027-c4nqcpak"
COUNTIES = SITE / "data/IL.json"
AMB = SITE / "standards/IL2027-ambetter.json"
BROCHURE = RAW / "il2027-bcbs/brochure-il-2027.pdf"
HISTORY = ROOT / "raw/parity20/illinois-sbe-qhp-puf.zip"


def historical():
    with ZipFile(HISTORY) as z:

        def rows(table):
            with z.open(f"IL{table}05052026.csv") as f:
                for r in csv.DictReader(TextIOWrapper(f, encoding="cp1252")):
                    if (
                        r["BUSINESS YEAR"] == "2026"
                        and r["STATE CODE"] == "IL"
                        and r["MARKET COVERAGE"] == "Individual"
                    ):
                        yield r

        previous = unique(
            (
                r
                for r in rows("Plans")
                if r["DENTAL ONLY PLAN"] == "No"
                and r["PLAN ID"] == r["STANDARD COMPONENT ID"] + "-01"
                and r["QHP NONQHP TYPE ID"] in ("Both", "On the Exchange")
            ),
            lambda r: r["STANDARD COMPONENT ID"],
        )
        service = defaultdict(set)
        restricted = set()
        for row in rows("ServiceAreas"):
            if row["DENTAL PLAN ONLY"] != "No":
                continue
            key = row["ISSUER ID"], row["SERVICE AREA ID"]
            if row["PARTIAL COUNTY"] != "false" or row["ZIP CODE"]:
                restricted.add(key)
            else:
                service[key].add(row["COUNTY"][-5:])
        return {
            pid: (
                r["NETWORK ID"],
                r["SERVICE AREA ID"],
                service[pid[:5], r["SERVICE AREA ID"]],
            )
            for pid, r in previous.items()
            if (pid[:5], r["SERVICE AREA ID"]) not in restricted
            and pid.startswith(r["ISSUER ID"] + "IL")
        }


PINS_IL = {
    HISTORY: "59c46abf772009bc4783ae7336f4f27d72d67b13749eb1b9b5b649339491fb5e",
    COUNTIES: "d84fc79ae7f49f9f625750b4dfdc07751d243fbf915f4534daee17f0ec1d4d76",
    AMB: "48a894d2fb266156ccd88236d0e26259a0adb98ffacc7ed645958eb41d7ed313",
    CACHE
    / "attempts.jsonl": "e2ba3d7e195545942f31b3250af71add058061ae52e876bf4a72e725f154d01f",
    PRIOR
    / "initial_rates.parquet": "fa4a3450e06a09c59b5d71eaba351f16e43d4931e5fb4306920537c50943a264",
    PRIOR
    / "references.json": "f93941ecab9ef4c19683ea09182d192f02013cb5acc7e3c93cd565f600a69469",
    BROCHURE: "e8f5eb507e5711d24fd38b8a613957515d42424acac6bf4447402393de152bff",
    AREAS / "plans.csv": PINS[AREAS / "plans.csv"],
    AREAS / "offerings.csv": PINS[AREAS / "offerings.csv"],
}


def roster(page, counties):
    names = {v[0].removesuffix(" County"): fips for fips, v in counties.items()}
    groups = {}
    for label, i in [
        ("Celtic", "27833"),
        ("MercyCare", "54322"),
        ("Oscar", "11574"),
        ("United", "42529"),
    ]:
        body = page.split("•   " + label + " – ", 1)[1].split("•", 1)[0]
        # Remove the map legend in the right column, repair a missing separator in Oscar's line.
        body = " ".join(
            re.split(r"\s{4,}", line.strip())[0]
            for line in body.splitlines()
            if line.strip()
        )
        body = (
            body.split(". ", 1)[0] if ". " in body and "St. Clair" not in body else body
        )
        labels = (
            body.strip()
            .removesuffix(".")
            .replace("DuPage Kane", "DuPage, Kane")
            .replace(", and ", ", ")
            .split(", ")
        )
        groups[i] = {names[n] for n in labels}
    groups["36096"] = set(names.values())
    return groups


def ambetter(counties, scope, filings):
    names = {v[0].removesuffix(" County").casefold(): f for f, v in counties.items()}
    page = (CACHE / "counties.html").read_text()
    require("AMB-IL-Map-2027.png" in page, "Map year")
    listed = {
        s.strip().casefold()
        for s in re.findall(r"<li>([^<]+)(?:<br\s*/?>\s*)?</li>", page)
    }
    require(
        scope == {names[k] for k in listed & names.keys()} and len(scope) == 46,
        "Ambetter map mismatch",
    )
    index = (CACHE / "roster.html").read_text()
    require("Plans may vary by county" in index, "Issuer warning changed")
    for product in ("27833IL014", "27833IL015"):
        require(
            f"https://api.centene.com/EOC/2027/{product}.pdf" in index,
            "Missing contract",
        )
        text = " ".join(pdf(CACHE / (product + ".pdf")).split())
        require(
            product + "-2027" in text
            and "receive precise service area boundaries from our website" in text,
            "Recheck enrollment evidence",
        )
    sbcs = {}
    for r in json.loads(AMB.read_bytes())["plans"]:
        if r["variant"] != "Base":
            continue
        for vid, url in [(r["id"], r["source"]), *r["also"]]:
            pid = vid.removesuffix("-01")
            require(
                pid not in sbcs
                and vid == pid + "-01"
                and url == f"https://api.centene.com/SBC/2027/{vid}.pdf"
                and r["name"] == "Ambetter " + filings[pid]["name"],
                "Issuer SBC mismatch",
            )
            sbcs[pid] = url
    require(
        sbcs.keys() == {p for p in filings if p.startswith("27833IL")}
        and len(sbcs) == 25,
        "Celtic IDs",
    )
    return sbcs


def possible(issuer, network, areas, rosters, counties):
    candidates = {c for c in rosters[issuer] if counties[c][1] in areas}
    if issuer == "36096" and network == "ILN003":
        candidates = {
            c
            for c in candidates
            if counties[c][0]
            in {
                "Cook County",
                "DuPage County",
                "Kane County",
                "Kankakee County",
                "Will County",
            }
        }
    return candidates


def current(name):
    with (AREAS / name).open() as f:
        for r in csv.DictReader(f):
            if r["state"] == "IL" and r["year"] == "2027":
                yield r


def review():
    state_files = json.loads(Path("scripts/il2027_sources.json").read_bytes())
    pins = {**PINS_IL, **{STATE / k: v for k, v in state_files.items()}}
    for p, sha in pins.items():
        require(digest(p) == sha, "Review input " + str(p))
    attempts = [
        json.loads(s) for s in (CACHE / "attempts.jsonl").read_text().splitlines()
    ]
    for r in attempts:
        require(
            r["status"] == 200 and digest(CACHE / r["file"]) == r["sha256"],
            "Changed issuer page",
        )
    pages = pdf(STATE / "analysis.pdf").split("\f")
    require(
        "263 unique health plans" in pages[3] and "HCSC – All counties." in pages[6],
        "Review state roster",
    )
    counties = json.loads(COUNTIES.read_bytes())
    coverage = roster(pages[6], counties)
    require(
        {k: len(v) for k, v in coverage.items()}
        == {"27833": 46, "11574": 6, "36096": 102, "54322": 4, "42529": 31},
        "County universe",
    )
    filings = urr("IL", 2027)
    links = ambetter(counties, coverage["27833"], filings)
    guide = pdf(BROCHURE)
    require(
        "Coverage in all 102 counties in" in guide
        and "counties: Cook, DuPage, Kane," in guide
        and "Kankakee and Will" in guide,
        "Review POS footprint",
    )
    plans = unique(current("plans.csv"), lambda r: r["hios_id"])
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as db:
        schedules = db.execute(
            """select hios_id,area,source_id,count(distinct age_band),min(monthly_cents),max(monthly_cents) filter (where age_band='21')
              from read_parquet(?) where basis='initial_filing' and effective='2027-01-01' and expires='2027-12-31' group by all""",
            [str(PRIOR / "initial_rates.parquet")],
        ).fetchall()
    rates = defaultdict(dict)
    for pid, region, source, n, low, amount in schedules:
        require(
            source.upper() == filings[pid]["serff"]
            and n == 51
            and low > 0
            and region not in rates[pid],
            "Schedule identity",
        )
        rates[pid][region] = amount
    require(
        len(plans) == 263 and plans.keys() == rates.keys() == filings.keys(),
        "Roster mismatch",
    )
    actual = defaultdict(set)
    for r in current("offerings.csv"):
        pid = r["hios_id"]
        c = r["county"]
        require(
            c not in actual[pid]
            and r["partial"] == "0"
            and not r["zips"]
            and r["rating_area"] == counties[c][1]
            and all(
                r[k] == plans[pid][k] for k in ("issuer", "network", "service_area")
            ),
            "Review preliminary county scope",
        )
        actual[pid].add(c)
    minima = defaultdict(list)
    for r in json.loads((PRIOR / "references.json").read_bytes()):
        if r["retained"] and r["status"] == "unique":
            (pid,) = r["exact_ids"]
            require(rates[pid][r["area"]] == r["monthly_cents"], "State example drift")
            minima[pid, r["county"]].append(r["page"])
    previous = historical()
    rows = []
    extra = []
    for pid, p in sorted(plans.items()):
        issuer = p["issuer"]
        f = filings[pid]
        require(
            f["issuer"] == issuer
            and p["published"] == "Yes"
            and p["exchange"] in ("Both", "On the Exchange"),
            "Review CMS scope",
        )
        expected = possible(issuer, p["network"], rates[pid], coverage, counties)
        require(
            actual[pid] and actual[pid] <= expected,
            "Preliminary county outside regulator evidence",
        )
        if issuer != "36096":
            require(actual[pid] == expected, "Regulator scope differs")
        for c in sorted(expected):
            area = counties[c][1]
            row = {
                "state": "IL",
                "year": 2027,
                "county": c,
                "hios_id": pid,
                "issuer": issuer,
                "filing": f["submission"],
                "serff": f["serff"],
                "name": f["name"],
                "rbis_name": p["name"],
                "rating_area": area,
                "network": p["network"],
                "service_area": p["service_area"],
                "initial_age21_cents": rates[pid][area],
                "issuer_sbc": links.get(pid),
                "unique_price_pages": minima[pid, c],
                "all_candidates_agree": actual[pid] == expected,
                "same_2026_area": previous.get(pid)
                == (p["network"], p["service_area"], actual[pid]),
                "same_2026_counties": pid in previous
                and previous[pid][2] == actual[pid],
            }
            if c in actual[pid]:
                rows.append(row)
            else:
                extra.append(row)
    require(len(rows) == 2270 and len(extra) == 80, "Review 2027 Illinois census")
    return {
        "private": True,
        "checked": datetime.now(UTC).isoformat(),
        "verified_offers_added": 0,
        "scope": "Preliminary CMS geography cross-checked against state issuer counties and initial priced areas. No confirmation of final exchange sales, ZIP eligibility or rates.",
        "sources": attempts,
        "state_reference": report.SOURCE,
        "inputs": {str(k): v for k, v in pins.items()},
        "pairs": rows,
        "excluded_by_cms": extra,
    }


def main():
    result = review()
    with reservation(20_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="il-issuer-areas-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
        print(
            out,
            Counter(r["issuer"] for r in result["pairs"]),
            len(result["excluded_by_cms"]),
        )


if __name__ == "__main__":
    main()

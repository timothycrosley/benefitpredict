"""Private 2027 New York DFS household tiers with service-area reconciliation.

Use --cache to select the retained directory of NY DFS filings.
The audit requires python-calamine, DuckDB and pdftotext.
"""

import argparse
import csv
import json
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_cdphp import PIN, classify
from scripts.marketplace_ny import FILINGS, SITE, cents, inventory
from scripts.marketplace_or_individual import CMS, DATES, SHA, metadata, read_warehouse
from scripts.marketplace_rbis_benefits import ARCHIVE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PROOF = ROOT / "reports/national-coordination/discovery/ny-94788-v1-s3jwwrck/proof.json"
COUNTIES = SITE / "data/NY.json"
MVP = "56184NY0220002"
TIERS = ["individual", "couple", "parent", "family"]
LABELS = ["Individual", "Couple", "Subscriber + dependents", "Couple + dependents"]
HEADERS = [
    "Plan ID*",
    "Rating Area ID*",
    "Tobacco*",
    "Age*",
    "Individual Rate*",
    "Individual Tobacco Rate*",
    "Couple*",
    *[
        f"{a} and {b}*"
        for a in ("Primary Subscriber", "Couple")
        for b in ("One Dependent", "Two Dependents", "Three or More Dependents")
    ],
]
NOTICE = "Approved 2027 New York DFS monthly household premiums before subsidies. One, two and three or more dependents have equal prices within each displayed tier. Verify address, dependent eligibility and catastrophic eligibility with NY State of Health. Child-only policies are excluded. Highmark Buffalo has a federal service area conflict. MetroPlus and UnitedHealthcare have conflicting individual rates in Exhibit 23. The approved rate template supplies every price."


def tiers(values):
    require(
        len(values) == 8 and all(type(v) is int and v > 0 for v in values),
        "Missing filed amount",
    )
    require(
        len(set(values[2:5])) == len(set(values[5:])) == 1, "Dependent prices differ"
    )
    return [values[i] for i in (0, 1, 2, 5)]


def schedules(cache, adult):
    from scripts import national_ny as ny

    result = {}
    for issuer, (slug, *_) in ny.SOURCES.items():
        file = cache / (slug + "_ApprRatesTemplate")
        docs = {file.name: file.read_bytes()}
        if docs[file.name].startswith(b"PK"):
            with ZipFile(file) as z:
                docs = {n: z.read(n) for n in z.namelist()}
        for name, data in docs.items():
            table = ny.sheet(data, 2)
            require(
                table[11][:13] == HEADERS and "2027" in table[0][0],
                "NY template columns",
            )
            for n, row in enumerate(table[13:], 14):
                p = row[0]
                if p not in adult:
                    continue
                r = adult[p]
                a = row[1].removeprefix("Rating Area ")
                values = [cents(v) for v in [row[4], *row[6:13]]]
                require(
                    r["issuer"] == issuer
                    and row[2] in ("", "No Preference")
                    and row[3] in ("", "Family Option")
                    and row[5] in ("", 0)
                    and r["approved_household_cents"][a] == values
                    and (p, a) not in result,
                    "Ambiguous schedule",
                )
                result[p, a] = {
                    "plan_id": p,
                    "area": a,
                    "source": file.name,
                    "member": name,
                    "table_row": n,
                    "tobacco_field": row[2],
                    "age_field": row[3],
                    "eight_cents": values,
                    "prices": tiers(values),
                    "exhibit_individual": r["exhibit_monthly_cents"][a],
                }
    require(
        len(result)
        == sum(len(r["approved_household_cents"]) for r in adult.values())
        == 741,
        "Incomplete region schedules",
    )
    return result


def federal(adult, counties):
    idx = {
        name.upper()
        .removesuffix(" COUNTY")
        .replace("ST. LAWRENCE", "SAINT LAWRENCE"): c
        for c, (name, *_) in counties.items()
    }
    plans = {}
    areas = defaultdict(set)
    with read_warehouse() as z:
        for r in metadata(z, "INSURANCE_PLAN"):
            p = r["HIOS Plan ID"]
            if p not in adult or r["Plan Effective Date"] != DATES[0]:
                continue
            require(
                p not in plans
                and r["HIOS Product ID"] == p[:10]
                and r["Market Coverage"] == "Individual"
                and r["Dental Only Plan"] == "No"
                and r["QHP\\Non QHP"] == "Both"
                and r["Plan Expiration Date"] == DATES[1]
                and r["Plan Published Indicator"] == "Yes"
                and r["Life Cycle Status Name"].strip()
                in {"Published", "System Validated", "Issuer Validated"}
                and r["Level of Coverage"].removeprefix("Expanded ")
                == adult[p]["metal"]
                and r["Child Only Offering"]
                in {"Allows Adult-Only", "Allows Adult and Child-Only"},
                "Federal plan " + p,
            )
            plans[p] = r
        keys = {(p[:5], r["Service Area ID"]) for p, r in plans.items()}
        for r in metadata(z, "ISSUER_SERVICE_AREA"):
            key = r["HIOS Issuer ID"], r["Service Area ID"]
            if key not in keys or r["Market"] != "Individual":
                continue
            c = idx[r["County Name"]]
            require(
                r["State"] == "No"
                and r["Partial County"] == "No"
                and not r["Service Area Zip Code (s) "]
                and c not in areas[key],
                "Mixed county",
            )
            areas[key].add(c)
    require(
        len(plans) == 199
        and plans[MVP]["Plan Type"] == "HMO"
        and plans[MVP]["Service Area ID"] == "NYS001"
        and plans[MVP]["Network ID"] == "NYN001",
        "Federal plan roster",
    )
    return plans, {
        (p, c) for p, r in plans.items() for c in areas[p[:5], r["Service Area ID"]]
    }


def manual(cache, counties, issuer, page, sources):
    from scripts import national_ny as ny

    slug, _, _, digest = ny.SOURCES[issuer]
    name = slug + "_Application"
    path = cache / name
    require(hashfile(path) == digest, "State filing digest")
    sources[name] = {
        "url": ny.BASE + ny.FILES[2][0] + "/" + name,
        "sha256": digest,
        "page": page,
    }
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", str(page), "-l", str(page), path, "-"], text=True
    )
    names = {
        n.removesuffix(" County").upper().replace("ST. LAWRENCE", "SAINT LAWRENCE"): c
        for c, (n, *_) in counties.items()
    }
    flat = " ".join(text.upper().replace("COUTNY", "COUNTY").split())
    if issuer == "MVP Health Care":
        entries = {
            names[n]: (a, flag)
            for n, a, flag in re.findall(
                r"^([A-Z ]+?)\s+([1-8]) .+?\s+(Yes|No)\s+[\d.]+\s*$", text, re.MULTILINE
            )
        }
        require(
            len(entries) == 62
            and all(counties[c][1] == a for c, (a, _) in entries.items()),
            "MVP HMO market",
        )
        return {c for c, (_, flag) in entries.items() if flag == "Yes"}
    if issuer == "EmblemHealth":
        return {
            c
            for n, c in names.items()
            if any(
                s.strip().upper().startswith(n + " ") and "All Plans" in s
                for s in text.splitlines()
            )
        }
    if issuer == "Highmark":
        flat = flat.split("COUNTIES FACTOR", 1)[1].split("NOTES:")[0]
    if issuer == "Independent Health":
        flat = flat.split("THESE COUNTIES INCLUDE", 1)[1].split(".")[0]
    if issuer == "MetroPlusHealth":
        return {c for n, c in names.items() if n + " COUNTY" in flat}
    return {
        c for n, c in names.items() if re.search(r"\b" + re.escape(n) + r"\b", flat)
    }


def audit(cache):
    from scripts import national_ny as ny

    require(
        hashfile(PROOF) == PIN
        and hashfile(COUNTIES)
        == "c589219cdde1813599beaec9d77b4d57326172267392e7d6196f0206360e7d84"
        and hashfile(FILINGS)
        == "8d58d347019b129de892cbd360e643a6ca5ca40cf37c567d3b15afd53d6bd6a3",
        "Geography control",
    )
    retain, held, child = classify(json.loads(PROOF.read_bytes()))
    counties = json.loads(COUNTIES.read_bytes())
    with FILINGS.open() as f:
        cms = {
            r["hios_id"]: r
            for r in csv.DictReader(f)
            if r["state"] == "NY" and r["year"] == "2027"
        }
    byid, conflicts, sources = inventory(cache, cms)
    adult = {p: r for p, r in byid.items() if not r["child_only"]}
    require(
        len(adult) == 236
        and len(byid) == 297
        and Counter(x["issuer"] for x in conflicts)
        == {"UnitedHealthcare": 33, "MetroPlusHealth": 12},
        "Exhibit controls",
    )
    rates = schedules(cache, adult)
    plans, areas = federal(adult, counties)
    roster = {}
    pins = {}
    for c, (name, a, key) in counties.items():
        path = SITE / f"data/NY27/{c}.json"
        pins[str(path)] = hashfile(path)
        data = json.loads(path.read_bytes())
        require(data["year"] == 2027, "Catalog year")
        for r in data["plans"]:
            p = r["id"]
            require(
                (p, c) not in roster
                and p in adult
                and r["metal"] == adult[p]["metal"]
                and r["issuer"] == adult[p]["issuer"]
                and rates[p, a]["eight_cents"] == r["rates"][a],
                "Catalog drift " + p,
            )
            roster[p, c] = r
    require(
        len(roster) == 4473
        and {(p, c) for p, c in roster if p.startswith("94788")} == retain | held
        and not child & roster.keys(),
        "County scope",
    )
    selected = roster.keys() - held
    extras = areas - selected
    new = {(p, c) for p, c in extras if (p, counties[c][1]) in rates}
    disputed = {(p, c) for p, c in selected if p in plans and (p, c) not in areas}
    require(
        len(new) == 40
        and all(p == MVP for p, c in new)
        and len(disputed) == 192
        and all(
            p.startswith("40064")
            and counties[c][1] == "2"
            and set(adult[p]["approved_household_cents"]) == {"2"}
            for p, c in disputed
        )
        and len(extras - new) == 312
        and all(p.startswith("40064") for p, c in extras - new),
        "Geographic disagreement",
    )
    selected |= new
    for issuer, page, size in [
        ("MVP Health Care", 37, 45),
        ("Highmark", 9, 21),
        ("EmblemHealth", 25, 28),
        ("Independent Health", 11, 8),
        ("MetroPlusHealth", 11, 5),
    ]:
        approved = manual(cache, counties, issuer, page, sources)
        require(
            len(approved) == size,
            "Manual county count " + issuer + " " + str(len(approved)),
        )
        for p, r in adult.items():
            if r["issuer"] != issuer:
                continue
            actual = {c for pid, c in selected if pid == p}
            expected = {c for c in approved if (p, counties[c][1]) in rates}
            require(
                actual == expected
                or (p == "88582NY0180001" and len(actual) == 3 and actual < expected),
                "Manual geography " + p,
            )
    rows = []
    for p, c in sorted(selected):
        n, a, _ = counties[c]
        record = adult[p]
        issuer = record["issuer"]
        schedule = rates[p, a]
        source = sources[schedule["source"]]
        app = ny.SOURCES[issuer][0] + "_Application"
        geography = (
            "CMS Plan Finder 2027"
            if (p, c) in areas
            else "DFS filing and continuing county"
        )
        conflict = (p, c) in disputed
        mismatch = schedule["exhibit_individual"] != schedule["prices"][0]
        if app in sources:
            geography += " · DFS application p. " + str(sources[app]["page"])
        rows.append(
            {
                "state": "NY",
                "year": 2027,
                "county": c,
                "county_name": n,
                "area": a,
                "plan_id": p,
                "name": roster[p, c]["name"]
                if (p, c) in roster
                else plans[p]["Plan Marketing Name"],
                "carrier": issuer,
                "metal": record["metal"],
                "dependent_limit": record["dependent_limit"],
                "geography": geography,
                "federal_area_conflict": conflict,
                "exhibit_rate_conflict": mismatch,
                "serff": record["serff"],
                "source_url": source["url"],
                "source_sha": source["sha256"],
                "prices": schedule["prices"],
            }
        )
    require(
        len(rows) == 4135 and sum(r["exhibit_rate_conflict"] for r in rows) == 214,
        "Final schedule scope",
    )
    for name, entry in sources.items():
        entry["path"] = str(cache / name)
    sources["federal"] = {"path": str(ARCHIVE), "url": CMS, "sha256": SHA}
    sources["cdphp"] = {"path": str(PROOF), "sha256": PIN}
    return (
        rows,
        sorted(new),
        sources,
        {
            "catalog": pins,
            "schedules": list(rates.values()),
            "exhibit_conflicts": conflicts,
            "cdphp_excluded": sorted(held),
            "no_area_rate": sorted(extras - new),
            "federal_area_conflict": sorted(disputed),
            "federal_plans": plans,
            "federal_counties": sorted(areas),
        },
    )


def comparison(rows):
    payload = {}
    for r in rows:
        c, p = r["county"], r["plan_id"]
        label = f"Dependent age limit {r['dependent_limit']} · {r['geography']}"
        if r["federal_area_conflict"]:
            label = "Federal service area conflict · " + label
        if r["exhibit_rate_conflict"]:
            label = "Exhibit 23 rate conflict · " + label
        payload.setdefault(c, [r["county_name"], r["area"], []])[2].append(
            [
                p,
                r["name"],
                r["carrier"],
                r["metal"],
                label,
                r["prices"],
                None,
                "",
                r["source_url"],
            ]
        )
    text = Path(__file__).with_name("marketplace_individual.html").read_text()
    text = (
        text.replace("New Mexico", "New York")
        .replace("individual premiums", "household premiums")
        .replace("Individual premiums", "Household premiums")
        .replace("Age band", "Household")
        .replace("age.value='40'", "age.selectedIndex=0")
    )
    text = re.sub("<p>Compare one person.*?</p>", "<p>" + NOTICE + "</p>", text)
    text = re.sub(
        "<p>Source.*?</p>",
        "<p>Each plan links to its approved DFS rate template. Rates are household totals. No tobacco or age adjustment has been applied.</p>",
        text,
    )
    text = (
        text.replace("document.getElementById('source').href=url;", "")
        .replace(" · Rate pages ", " · ")
        .replace("View filed rates", "Approved DFS rate template")
    )
    text = re.sub(r"  const terms=.*?\n \}\}", " }}", text, flags=re.DOTALL)
    require(
        text.count("PLAN_DATA") == 1
        and "Benefit details unavailable" not in text
        and "age.selectedIndex=0" in text,
        "Comparison changed",
    )
    return text.replace(
        "PLAN_DATA",
        json.dumps([payload, {}, LABELS, ""], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def build(cache):
    rows, new, sources, review = audit(cache)
    html = comparison(rows)
    expected = {
        (r["county"], r["plan_id"], t): v
        for r in rows
        for t, v in zip(TIERS, r["prices"], strict=True)
    }
    require(len(expected) == 16540, "Tier count")
    with (
        reservation(60000000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "400MB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        folder = Path(
            tempfile.mkdtemp(
                prefix="ny-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        output = data_directory(folder / "NY") / "family.parquet"
        db.execute(
            """copy (select * exclude(prices),unnest(?) tier,unnest(prices) monthly_cents from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [TIERS, rows, str(output)],
        )
        for c, p, t, v in db.execute(
            "select county,plan_id,tier,monthly_cents from read_parquet(?)",
            [str(output)],
        ).fetchall():
            require(expected.pop((c, p, t)) == v, "Tier mismatch")
        require(not expected, "Incomplete tiers")
        with (folder / "new.csv").open("w") as f:
            writer = csv.writer(f)
            writer.writerow(["county", "plan_id"])
            writer.writerows((c, p) for p, c in new)
        (folder / "index.html").write_text(html)
        (folder / "review.json").write_text(json.dumps(review, sort_keys=True))
        manifest = {
            "private": True,
            "family": {"NY": hashfile(output)},
            "tiers": TIERS,
            "tier_labels": LABELS,
            "web": hashfile(folder / "index.html"),
            "review": hashfile(folder / "review.json"),
            "listings": len(rows),
            "tier_rows": len(rows) * len(TIERS),
            "plans": 236,
            "new": hashfile(folder / "new.csv"),
            "new_listings": len(new),
            "sources": sources,
            "filings": {"path": str(FILINGS.resolve()), "sha256": hashfile(FILINGS)},
            "counties": {"path": str(COUNTIES), "sha256": hashfile(COUNTIES)},
            "new_evidence": {
                "plan_id": MVP,
                "service_area": "NYS001",
                "network": "NYN001",
                "federal": "federal",
                "filing": "MVP_HP_IND_BOTHX_MVPH-134941994_Application",
                "exhibit": "MVP_HP_IND_BOTHX_MVPH-134941994_FinalExhibits",
                "rates": "MVP_HP_IND_BOTHX_MVPH-134941994_ApprRatesTemplate",
                "pages": [8, 28, 37, 43],
                "scope": "MVP Secure catastrophic HMO on exchange, 45 HMO counties from page 37 also on CMS Plan Finder. Five continuing counties plus 40 new. Eligibility restrictions apply.",
            },
            "federal_area_conflicts": 192,
            "exhibit_rate_conflicts": 214,
            "cdphp_held": 378,
            "child_only_excluded": 61,
            "limitations": NOTICE
            + " State rate templates override inconsistent individual exhibit amounts. Highmark western service relies on region 2 in the state manual, the exchange exhibit, the approved rate template and prior catalog. County membership is not inferred through the erroneous federal area. No benchmark, premium subsidy, child-only or dependent eligibility determination.",
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    out = build(parser.parse_args().cache)
    print(out, hashfile(out / "manifest.json"))

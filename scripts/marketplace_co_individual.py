"""Colorado preliminary individual rates with issuer, geography and market checks.

Use the public plan directory for independent county and plan-name agreement,
not as authority for a premium. Keep URR comparisons diagnostic. Neither is
a substitute for the exact federal preliminary schedule or an exchange quote.
"""

import csv
import json
import re
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_kentucky import SOURCE, model, urr
from scripts.marketplace_or_individual import (
    AGES,
    BANDS,
    CMS,
    DATES,
    SHA,
    metadata,
    premiums,
    read_warehouse,
)
from scripts.national_colorado import US, directory
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
CAT = RAW / "filing-7c46606fff1da5db"
REPORT = RAW / "filing-a17d86418fb2270d"
PINS = {
    CAT: "62001ac447b65d526a3010b7343965665804259d00cf867712e89b10ea189dc1",
    REPORT: "9189aae8ee9a5f96c4e4b8e55881c696cc6f6024f54cbf2bfe94439003e3c7a8",
}
ISSUERS = {"76680", "55584", "97879"}
ONE = "No Preference"
TWO = "Tobacco User/Non-Tobacco User"
NOTICE = "Preliminary 2027 CMS Plan Finder premiums before subsidies. Includes Anthem, Rocky Mountain Health Plans and Select Health only. Confirm quotes and eligibility at Connect for Health Colorado. Catastrophic plans have special eligibility rules."


def quote(x):
    require(
        len(x) == 17
        and x[1:3] == DATES
        and x[3] in BANDS
        and re.fullmatch("Rating Area [1-9]", x[5])
        and not any(x[8:15])
        and x[15:] == [x[0][:5], "Individual"]
        and x[15] in ISSUERS,
        "Rate scope",
    )
    require(
        x[4] == (ONE if x[15] == "76680" else TWO) and bool(x[7]) == (x[4] == TWO),
        "Tobacco designation",
    )

    def cents(s):
        require(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", s), "Invalid amount")
        return int(Decimal(s) * 100)

    b = cents(x[6])
    t = cents(x[7]) if x[4] == TWO else b
    require(t >= b > 0, "Rate order")
    return (x[0], x[5][-1], x[3]), (b, t)


def scope(z, counties, plans):
    geo = {
        r["FIPS"]: (r["County"], r["Rating Area ID"])
        for r in metadata(z, "STATE_RATING_AREA")
        if r["Market"] == "Individual" and r["State"] == "Colorado"
    }
    require(
        geo
        == {
            c: (n.removesuffix(" County").upper(), a)
            for c, (n, a, _) in counties.items()
        },
        "Rating geography",
    )
    names = {n: c for c, (n, a) in geo.items()}
    found = {}
    for r in metadata(z, "INSURANCE_PLAN"):
        p = r["HIOS Plan ID"]
        if p not in plans:
            continue
        ref = plans[p][0]
        require(
            p not in found
            and p[:10] == r["HIOS Product ID"]
            and r["Market Coverage"] == "Individual"
            and r["Dental Only Plan"] == "No"
            and r["QHP\\Non QHP"] in ("Both", "On the Exchange")
            and r["Plan Published Indicator"] == "Yes"
            and r["Life Cycle Status Name"].strip()
            in ("System Validated", "Issuer Validated")
            and [r["Plan Effective Date"], r["Plan Expiration Date"]] == DATES
            and ref["name"] == r["Plan Marketing Name"]
            and ref["metal"] == r["Level of Coverage"]
            and ref["type"] == r["Plan Type"],
            "Exchange scope " + p,
        )
        found[p] = {
            "area": r["Service Area ID"],
            "network": r["Network ID"],
            "lifecycle": r["Life Cycle Status Name"],
        }
    require(found.keys() == plans.keys(), "Missing exchange IDs")
    areas = defaultdict(set)
    keys = {(p[:5], v["area"]) for p, v in found.items()}
    for r in metadata(z, "ISSUER_SERVICE_AREA"):
        key = r["HIOS Issuer ID"], r["Service Area ID"]
        if key not in keys or r["Market"] != "Individual":
            continue
        require(
            r["State"] in ("Yes", "No")
            and r["Partial County"] == "No"
            and not r["Service Area Zip Code (s) "],
            "Mixed area",
        )
        for c in counties if r["State"] == "Yes" else [names[r["County Name"]]]:
            require(c not in areas[key], "Duplicate county")
            areas[key].add(c)
    for p, info in found.items():
        require(
            sorted(areas[p[:5], info["area"]]) == sorted(plans[p][1]),
            "Directory disagreement",
        )
    return found


def audit():
    for path, d in PINS.items():
        require(hashfile(path) == d, "Source changed")
    counties = json.loads((US / "CO.json").read_bytes())
    allplans = directory(CAT.read_text())
    filings = urr("CO", 2027)
    require(
        allplans.keys() == filings.keys() and len(allplans) == 148,
        "URR catalog mismatch",
    )
    plans = {p: v for p, v in allplans.items() if p[:5] in ISSUERS}
    require(
        len(plans) == 104
        and all(
            filings[p]["metal"] == v[0]["metal"].removeprefix("Expanded ")
            for p, v in plans.items()
        ),
        "Product metadata",
    )
    required = {(p, counties[c][1]) for p, (_, cs) in plans.items() for c in cs}
    with read_warehouse() as z:
        found = scope(z, counties, plans)
        rates = premiums(z, required, parser=quote)
    controls = {}
    with REPORT.open() as f:
        for row in csv.DictReader(f):
            controls[row["county_fips"]] = row
    evidence = {}
    for p, a in required:
        base, tobacco, files, numbers = zip(
            *(rates[p, a, age] for age in BANDS), strict=True
        )
        evidence[p, a] = {
            "id": p,
            "rating": a,
            **found[p],
            "serff": filings[p]["serff"],
            "rule": ONE if p.startswith("76680") else TWO,
            "base": list(base),
            "tobacco": list(tobacco),
            "source_rows": list(zip(files, numbers, strict=True)),
            "urr_age21_difference": base[7] - model(filings[p], a),
        }
    rows = []
    diagnostics = {}
    for c, (name, a, _) in counties.items():
        data = json.loads((US / "CO27" / (c + ".json")).read_bytes())
        expected = {p for p, (_, cs) in allplans.items() if c in cs}
        require(
            data["year"] == 2027
            and len(expected) == len(data["plans"])
            and expected == {p["id"] for p in data["plans"]},
            "County conflict",
        )
        prices = defaultdict(list)
        for item in data["plans"]:
            pid = item["id"]
            if pid not in plans:
                continue
            ref = plans[pid][0]
            require(
                all(item[k] == ref[k] for k in ("issuer", "name", "metal", "type")),
                "Plan drift",
            )
            record = evidence[pid, a]
            prices[item["metal"].removeprefix("Expanded ")].append(record["base"][26])
            # Keep documents accessible without flattening visit limits or tier exceptions.
            terms = {
                "id": pid,
                "ded": item["ded"],
                "max": item["max"],
                "source": item["links"].get("Summary of benefits")
                or item["links"]["Plan contract"],
                "benefits": {},
            }
            rows.append(
                {
                    "state": "CO",
                    "year": 2027,
                    "county": c,
                    "county_name": name,
                    "plan_id": pid,
                    "carrier": item["issuer"],
                    "name": item["name"],
                    "metal": item["metal"],
                    "area": a,
                    "zip_restrictions": "",
                    "source_pages": record["rule"],
                    "source_sha": SHA,
                    "source_url": CMS,
                    "standard_terms": json.dumps(terms),
                    "base": record["base"],
                    "tobacco": record["tobacco"],
                }
            )
        if expected <= plans.keys():
            observed = [min(prices["Bronze"]), *sorted(prices["Silver"])[:2]]
            reference = [
                int(Decimal(controls[c][k + "_age40"]) * 100)
                for k in ("cheapest_bronze", "cheapest_silver", "benchmark_silver")
            ]
            require(data["reference40"] == reference, "Changed broker comparison")
            diagnostics[c] = {"cms": observed, "broker": reference}
    require(
        len(rows) == 2008 and len(required) == 419 and len(diagnostics) == 30,
        "Unreviewed county scope",
    )
    require(
        all(v["cms"] == v["broker"] for v in diagnostics.values()),
        "Age 40 benchmark drift",
    )
    return rows, list(evidence.values()), diagnostics


def comparison(rows):
    payload = {}
    terms = {}
    for r in rows:
        c, p = r["county"], r["plan_id"]
        payload.setdefault(c, [r["county_name"], r["area"], []])[2].append(
            [
                p,
                r["name"],
                r["carrier"],
                r["metal"],
                r["source_pages"],
                r["base"],
                r["tobacco"],
                "",
                CMS,
            ]
        )
        terms[c + p] = json.loads(r["standard_terms"])
    template = Path(__file__).with_name("marketplace_individual.html").read_text()
    html = (
        template.replace("New Mexico", "Colorado")
        .replace(
            "Colorado Office of Superintendent of Insurance 2027 workbook",
            "CMS Plan Finder data (414 MB ZIP)",
        )
        .replace(
            "Each listing identifies its rating area and source column.",
            "No Preference means the same amount applies to both tobacco selections.",
        )
    )
    html = re.sub("<p>Compare one person.*?</p>", "<p>" + NOTICE + "</p>", html)
    html = html.replace(
        "</form>",
        '<label>Rate<select id="tobacco"><option value="no">Non-tobacco</option><option value="yes">Tobacco</option></select></label></form>',
    ).replace(
        "county.onchange=age.onchange=",
        "document.getElementById('tobacco').onchange=county.onchange=age.onchange=",
    )
    html = (
        html.replace("View filed rates", "CMS preliminary data (414 MB ZIP)")
        .replace("Filed benefits", "Benefit document")
        .replace(" · Rate pages ", " · Tobacco rule · ")
    )
    require(
        "Preliminary" in html
        and "Rate pages" not in html
        and html.count("PLAN_DATA") == 1,
        "Comparison template",
    )
    return html.replace(
        "PLAN_DATA",
        json.dumps([payload, terms, AGES, CMS], separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def build():
    rows, evidence, diagnostics = audit()
    html = comparison(rows)
    expected = {
        (r["county"], r["plan_id"], a): (b, t)
        for r in rows
        for a, b, t in zip(AGES, r["base"], r["tobacco"], strict=True)
    }
    count = len(expected)
    differing = sum(b != t for b, t in expected.values())
    require(count == 102408, "Age count")
    with (
        reservation(70000000) as root,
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
                prefix="co-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        output = data_directory(folder / "CO") / "individual.parquet"
        db.execute(
            """copy (select * exclude(base,tobacco),unnest(?) age_band,unnest(base) monthly_cents,unnest(tobacco) tobacco_monthly_cents from (select rec.* from unnest(?) t(rec))) to ? (compression zstd)""",
            [AGES, rows, str(output)],
        )
        for county, pid, age, b, t in db.execute(
            "select county,plan_id,age_band,monthly_cents,tobacco_monthly_cents from read_parquet(?)",
            [str(output)],
        ).fetchall():
            require(expected.pop((county, pid, age)) == (b, t), "Age premium mismatch")
        require(not expected, "Missing schedule")
        (folder / "index.html").write_text(html)
        (folder / "review.json").write_text(
            json.dumps(
                {"schedules": evidence, "age40_comparisons": diagnostics},
                sort_keys=True,
            )
        )
        manifest = {
            "private": True,
            "individual": {"CO": hashfile(output)},
            "web": hashfile(folder / "index.html"),
            "review": hashfile(folder / "review.json"),
            "listings": 2008,
            "age_rows": count,
            "separate_amounts": differing,
            "preliminary": True,
            "limitations": NOTICE
            + " The directory and URR check identity and geography. Age 40 comparisons use complete-market counties only. No individual rate approval is inferred.",
            "source": {"url": CMS, "sha256": SHA},
            "controls": {str(k): v for k, v in PINS.items()},
            "urr": SOURCE[RAW / "urr2027.zip"],
            "excluded": {
                "21032": "2026 evidence",
                "66699": "2026 evidence",
                "11555": "No Plan Finder match",
            },
            "tobacco_rules": dict(Counter(r["source_pages"] for r in rows)),
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return folder


if __name__ == "__main__":
    out = build()
    print(out, hashfile(out / "manifest.json"))

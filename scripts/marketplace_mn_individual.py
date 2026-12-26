"""Private preliminary 2027 Minnesota individual premium schedules and checks."""

import csv
import json
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import duckdb

from scripts.marketplace_kentucky import SOURCE, model, urr
from scripts.marketplace_minnesota import BOOK, BOOK_SHA, COST_SHA, COSTS, workbook
from scripts.marketplace_minnesota import audit as mn_audit
from scripts.marketplace_minnesota_rates import AREAS, TABLE
from scripts.marketplace_or_individual import (
    AGES,
    BANDS,
    CMS,
    DATES,
    SHA,
    premiums,
    read_warehouse,
)
from scripts.national_minnesota import DIGEST, parse
from scripts.national_minnesota import SOURCE as COMMERCE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RAW = ROOT / "raw/parity20"
STAGE = ROOT / "staging/national-coverage"
REPORT = ROOT / "reports/national-coordination/discovery"
RBIS = REPORT / "rbis-areas-v1-d03wgqdy"
RATES = REPORT / "rbis-rates-v1-zc19vgg3/rates.csv"
BOOKFILE = ROOT / "raw/national-coverage/mn2027/plans.xlsx"
EASY = STAGE / "mn2027-6ifkjhfd/benefits.parquet"
BLUE = STAGE / "mn2027blue-6km6ivo0/benefits.json"
PINS = {
    BOOKFILE: BOOK_SHA,
    TABLE: DIGEST,
    AREAS: "cda98d94f98611c33a82a516b6d031dfdfa1fc072172431b90b091bff3e30ed4",
    EASY: "c6909b6de1e8c8225ba413943d8f51c053bf154ce43ea81406d9f83ac2c099cd",
    BLUE: "99c22b50d83a468bf62e9f835e4434d937ded7f939407aa9d8960b7f88d24af9",
    RBIS
    / "manifest.json": "f3db83fcf7e7cf93e55ba9a2442ac992d51e2eb714038da09852d79363bf65b4",
    RATES: "4790a0066fd8c7e21bf6c9f306153334efcf0a50d0b1d22621d094da008ea4df",
}
ISSUERS = {"31616", "57129", "70373"}
ONE = "No Preference"
TWO = "Tobacco User/Non-Tobacco User"
NOTICE = "Preliminary 2027 CMS Plan Finder premiums before subsidies for one person. Includes only Blue Plus, Medica and Quartz. Confirm current premiums, address and eligibility at MNsure. Catastrophic plans have special eligibility rules. Household comparisons remain unresolved."


def scope(offered, counties):
    pins = json.loads((RBIS / "manifest.json").read_bytes())["files"]

    def read(name):
        require(hashfile(RBIS / name) == pins[name], "Geography source")
        with (RBIS / name).open() as f:
            yield from (r for r in csv.DictReader(f) if r["state"] == "MN")

    expected = {(r[0], r[2]): r for r in offered if r[2][:5] in ISSUERS}
    ids = {p for c, p in expected}
    found = {}
    for r in read("plans.csv"):
        p = r["hios_id"]
        require(
            p in ids
            and p not in found
            and p[:5] == r["issuer"]
            and p[:10] == r["product"]
            and r["year"] == "2027"
            and r["exchange"] == "Both"
            and r["published"] == "Yes"
            and r["validation"] in {"Published", "System Validated", "Issuer Validated"}
            and [r["effective"], r["expiration"]] == DATES,
            "Plan status " + p,
        )
        found[p] = r
    seen = set()
    for r in read("offerings.csv"):
        c, p = r["county"], r["hios_id"]
        require((c, p) in expected and (c, p) not in seen, "Offer identity")
        ref = found[p]
        require(
            all(r[k] == ref[k] for k in ("issuer", "year", "network", "service_area"))
            and r["partial"] == "0"
            and not r["zips"]
            and r["rating_area"] == counties[c][1]
            and ref["name"] == expected[c, p][3]
            and ref["metal"] == expected[c, p][5],
            "MNsure scope " + p,
        )
        seen.add((c, p))
    require(
        seen == expected.keys() and len(seen) == 1830 and len(ids) == 148,
        "Market drift",
    )
    return found


def check_market(prices, missing, benchmark):
    complete = not missing
    result = {
        "complete": complete,
        "missing": sorted(missing),
        "adult_reference": benchmark["adult"],
        "household_reference": benchmark["family"],
    }
    if complete:
        adult = sorted(r[26] for r in prices)[1]
        require(adult == benchmark["adult"], "Second silver mismatch")
        require(all(len(set(r[:4])) == 1 for r in prices), "Different under-18 rates")
        household = sorted(r[26] + r[0] for r in prices)[1]
        result.update(adult=adult, household_difference=household - benchmark["family"])
    return result


def audit():
    for path, d in PINS.items():
        require(hashfile(path) == d, "Source changed " + str(path))
    counties = json.loads(AREAS.read_bytes())
    benchmark = parse(
        subprocess.check_output(["pdftotext", "-layout", TABLE, "-"], text=True),
        counties,
    )
    filings = urr("MN", 2027)
    offered, _ = mn_audit(*workbook(BOOKFILE), filings, counties, benchmark)
    require(len(offered) == 2640 and len(filings) == 193, "Listing count")
    found = scope(offered, counties)
    required = {(p, counties[c][1]) for c, _, p, *_ in offered if p in found}
    with read_warehouse() as z:
        rates = premiums(z, required, parser=quote)
    matched = set()
    with RATES.open() as f:
        for x in csv.DictReader(f):
            if x["state"] != "MN":
                continue
            key = x["hios_id"], x["area"], x["age_band"]
            b, t, file, _line = rates[key]
            require(
                key not in matched
                and (b, t, file)
                == (
                    int(x["monthly_cents"]),
                    int(x["tobacco_monthly_cents"]) if x["tobacco_rule"] == TWO else b,
                    x["source"],
                )
                and bool(x["tobacco_monthly_cents"]) == (x["tobacco_rule"] == TWO)
                and x["tobacco_rule"] == (ONE if key[0].startswith("57129") else TWO),
                "Rate reconstruction",
            )
            matched.add(key)
    require(matched == rates.keys(), "Age completeness")
    evidence = {}
    for p, a in sorted(required):
        base, tobacco, files, numbers = zip(
            *(rates[p, a, age] for age in BANDS), strict=True
        )
        evidence[p, a] = {
            "id": p,
            "rating": a,
            "plan": found[p],
            "serff": filings[p]["serff"],
            "rule": ONE if p.startswith("57129") else TWO,
            "base": list(base),
            "tobacco": list(tobacco),
            "source_rows": list(zip(files, numbers, strict=True)),
            "urr_age21_difference": base[7] - model(filings[p], a),
        }
    rows = []
    with duckdb.connect(config={"threads": 1}) as db:
        easy = {
            p: (ded, oop)
            for p, ded, oop in db.execute(
                "select plan_id,deductible,oop from read_parquet(?) where source_sha=?",
                [str(EASY), COST_SHA],
            ).fetchall()
        }
    blue = json.loads(BLUE.read_bytes())
    prices = defaultdict(list)
    missing = defaultdict(set)
    for c, name, p, title, carrier, metal, network, formulary, standard, *_ in offered:
        if p not in found:
            missing[c].add(p)
            continue
        a = counties[c][1]
        record = evidence[p, a]
        if metal == "Silver":
            prices[c].append(record["base"])
        terms = None
        if standard:
            ded, oop = easy[p]
            terms = {
                "id": p,
                "ded": [ded],
                "max": [oop],
                "benefits": {},
                "source": COSTS,
            }
        elif p in blue:
            v = blue[p]
            require(
                v["variant"] == "01"
                and re.sub(" Plan [0-9]{3}$", "", v["name"]).replace(" HSA", "")
                == title,
                "SBC identity",
            )
            terms = {
                "id": p + "-01",
                "ded": v["deductible"][:1],
                "max": v["maximum"][:1],
                "benefits": {},
                "source": v["source"],
            }
        rows.append(
            {
                "state": "MN",
                "year": 2027,
                "county": c,
                "county_name": name,
                "plan_id": p,
                "carrier": carrier,
                "name": title,
                "metal": metal,
                "area": a,
                "zip_restrictions": "",
                "source_pages": record["rule"],
                "source_sha": SHA,
                "source_url": CMS,
                "standard_terms": json.dumps(terms) if terms else None,
                "base": record["base"],
                "tobacco": record["tobacco"],
            }
        )
    diagnostics = {
        c: check_market(prices[c], missing[c], benchmark[c]) for c in counties
    }
    require(
        len(rows) == 1830
        and len(required) == 258
        and sum(r["complete"] for r in diagnostics.values()) == 31
        and sum(bool(r.get("household_difference")) for r in diagnostics.values())
        == 27,
        "County checks",
    )
    return rows, list(evidence.values()), diagnostics


def quote(x):
    require(
        len(x) == 17
        and re.fullmatch(r"[0-9]{5}MN[0-9]{7}", x[0])
        and x[1:3] == DATES
        and x[3] in BANDS
        and re.fullmatch("Rating Area [1-9]", x[5])
        and not any(x[8:15])
        and x[15:] == [x[0][:5], "Individual"]
        and x[15] in ISSUERS,
        "Rate scope",
    )
    require(
        x[4] == (ONE if x[15] == "57129" else TWO) and bool(x[7]) == (x[4] == TWO),
        "Tobacco designation",
    )

    def cents(s):
        require(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", s), "Invalid amount")
        return int(Decimal(s) * 100)

    b = cents(x[6])
    t = cents(x[7]) if x[4] == TWO else b
    require(t >= b > 0, "Rate order")
    return (x[0], x[5][-1], x[3]), (b, t)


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
        if r["standard_terms"]:
            terms[c + p] = json.loads(r["standard_terms"])
    template = Path(__file__).with_name("marketplace_individual.html").read_text()
    html = (
        template.replace("New Mexico", "Minnesota")
        .replace(
            "Minnesota Office of Superintendent of Insurance 2027 workbook",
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
    require(count == 93330, "Age count")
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
                prefix="mn-individual-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        output = data_directory(folder / "MN") / "individual.parquet"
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
            "individual": {"MN": hashfile(output)},
            "web": hashfile(folder / "index.html"),
            "review": hashfile(folder / "review.json"),
            "listings": 1830,
            "age_rows": count,
            "separate_amounts": differing,
            "preliminary": True,
            "limitations": NOTICE
            + " The directory and URR check identity and geography. Age 40 comparisons use complete-market counties only. No individual rate approval is inferred.",
            "source": {"url": CMS, "sha256": SHA},
            "mnsure": BOOK,
            "commerce": COMMERCE,
            "household_method": "Second-lowest Silver base premium for one age-40 adult plus one child on the same plan, less Commerce household figure, cents. Diagnostic only.",
            "controls": {str(k): v for k, v in PINS.items()},
            "urr": SOURCE[RAW / "urr2027.zip"],
            "excluded": {
                "79888": "2026 evidence",
                "85654": "2026 evidence",
                "19541": "No Plan Finder match",
            },
            "tobacco_rules": dict(Counter(r["source_pages"] for r in rows)),
        }
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return folder


if __name__ == "__main__":
    out = build()
    print(out, hashfile(out / "manifest.json"))

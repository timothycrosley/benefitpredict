"""Private Virginia diagnostics for preliminary 2027 premiums. Never a quote."""

import csv
import json
import re
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from scripts.marketplace_kentucky import RAW, SOURCE, model, urr
from scripts.marketplace_va_remaining import APPROVAL, AREAS, PINS_IL, URL, page, review
from scripts.national import SITE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

VA = ROOT / "staging/national-coverage/va2027-kicuioo2"
SCC = VA.parent / "va-proof-8cd017s5/approval.pdf"
REF = SITE / "premiums/VA2027.json"
GEO = SITE / "data/VA.json"
RATES = AREAS.parent / "rbis-rates-v1-zc19vgg3/rates.csv"
PINS = {
    SCC: APPROVAL,
    REF: "76057f2efa8bc97f5e970a010d976410fcdc1fb83e84ca5617f378f6aa6bb310",
    GEO: "ba38805ec1dc73154be7027f08eb4dedcdc0b5d197d9715aba941a959a0b5014",
    RATES: "4790a0066fd8c7e21bf6c9f306153334efcf0a50d0b1d22621d094da008ea4df",
    **{path: PINS_IL[path] for path in (AREAS / "plans.csv", AREAS / "offerings.csv")},
}
AGES = ["0-14", *map(str, range(15, 64)), "64 and over"]


def schedules(rows):
    by_key = defaultdict(dict)
    for r in rows:
        if r["state"] != "VA":
            continue
        values = by_key[r["hios_id"], r["area"]]
        band = r["age_band"]
        require(
            band not in values
            and int(r["monthly_cents"]) > 0
            and not r["tobacco_monthly_cents"]
            and r["tobacco_rule"] == "No Preference",
            "VA age or tobacco ambiguity",
        )
        values[band] = int(r["monthly_cents"])
    output = {}
    for k, v in by_key.items():
        require(set(v) == set(AGES), "Incomplete Virginia schedule")
        amounts = [v[a] for a in AGES]
        require(
            amounts == sorted(amounts) and len(set(amounts[7:11])) == 1,
            "Unexpected VA age progression",
        )
        output[k] = amounts
    return output


def curve_test(values, curve):
    # For nearest-cent rounding the true age-21 base must lie in the intersection
    # of these half-open intervals. No imputed rates or missing bands are allowed.
    intervals = [
        (Fraction((2 * x - 1) * 500, c), Fraction((2 * x + 1) * 500, c), c)
        for x, c in zip(values, curve, strict=True)
    ]

    def fits(ignore=()):
        eligible = [(low, high) for low, high, c in intervals if c not in ignore]
        return max(v[0] for v in eligible) < min(v[1] for v in eligible)

    if fits():
        return "all"
    if fits((3000,)):
        return "except_64_plus"
    if fits((1000,)):
        return "except_21_to_24"
    return "unexplained"


def rank(ids, area, rates, plans):
    def ordered(metal):
        return sorted(
            (rates[pid, area][26], pid)
            for pid in set(ids)
            if plans[pid]["metal"].removeprefix("Expanded ") == metal
        )

    bronze = ordered("Bronze")
    silver = ordered("Silver")
    require(bronze and len(silver) > 1, "Insufficient VA comparison plans")
    return [bronze[0], silver[1]]


def compare():
    for path, pin in PINS.items():
        require(hashfile(path) == pin, "Virginia source drift " + path.name)
    refs = json.loads(REF.read_bytes())
    geo = json.loads(GEO.read_bytes())
    curve = refs["curve"]
    require(
        len(curve) == 51
        and curve[7] == 1000
        and curve[26] == 1278
        and curve[-1] == 3000,
        "VA age curve",
    )
    filings = urr("VA", 2027)
    section = (
        page(SCC, 1, "-layout")
        .split("ON and OFF Health Insurance Marketplace (HIX)")[1]
        .split("INDIVIDUAL OFF HIX")[0]
    )
    approved = {
        key: {"requested_average": before, "approved_average": after}
        for key, before, after in re.findall(
            r"([A-Z]{4}-\d{9})\s+(?:All|[\d, ]+?)\s+([\d.]+%)\s+([\d.]+%)", section
        )
    }
    require(
        approved.keys() == {v["serff"] for v in filings.values()}
        and len(approved) == 7,
        "VA individual approvals",
    )
    with RATES.open() as f:
        rates = schedules(csv.DictReader(f))
    with (AREAS / "plans.csv").open() as f:
        plans = {
            r["hios_id"]: r
            for r in csv.DictReader(f)
            if r["state"] == "VA" and r["year"] == "2027"
        }
    require(
        len(plans) == 73 and len(filings) == 85 and plans.keys() <= filings.keys(),
        "VA filing controls",
    )
    counties = defaultdict(set)
    partial = defaultdict(set)
    areas = defaultdict(set)
    current = defaultdict(set)
    for (pid, c), r in review(VA).items():
        current[pid, r["rating_area"]].add(c)
    with (AREAS / "offerings.csv").open() as f:
        for r in csv.DictReader(f):
            if r["state"] != "VA" or r["year"] != "2027":
                continue
            pid, c, a = r["hios_id"], r["county"], r["rating_area"]
            p = plans[pid]
            require(
                geo[c][1] == a
                and pid not in counties[c]
                and p["exchange"] == "Both"
                and p["published"] == "Yes"
                and all(p[k] == r[k] for k in ("issuer", "service_area", "network")),
                "VA offering mismatch",
            )
            counties[c].add(pid)
            areas[a].add(pid)
            if r["partial"] != "0" or r["zips"]:
                partial[c].add(pid)
    require(
        counties.keys() == refs["counties"].keys() == geo.keys()
        and len(counties) == 133
        and sum(map(len, counties.values())) == 4986
        and sum(map(len, partial.values())) == 106,
        "VA geography drift",
    )
    require(
        set(rates) == {(pid, a) for a, ids in areas.items() for pid in ids}
        and len(rates) == 497,
        "VA schedules drift",
    )
    details = {}
    summary = defaultdict(Counter)
    for (pid, a), values in rates.items():
        filing = filings[pid]
        errors = [
            x - model(filing, a, Decimal(factor) / 1000)
            for x, factor in zip(values, curve, strict=True)
        ]
        kind = curve_test(values, curve)
        target = current.get((pid, a), set())
        details[pid + "/" + a] = {
            "curve_fit": kind,
            "age40_preliminary_cents": values[26],
            "new_scope_counties": sorted(target),
            "serff": filing["serff"],
            "urr_exact": errors.count(0),
            "min_cents_delta": min(errors),
            "max_cents_delta": max(errors),
        }
        if target:
            summary[pid[:5]].update(
                {
                    kind: 1,
                    "schedules": 1,
                    "new_counties": len(target),
                    "urr_exact": errors.count(0),
                    "ages": len(errors),
                    "urr_full_schedules": int(not any(errors)),
                }
            )
    region = {a: rank(ids, a, rates, plans) for a, ids in areas.items()}
    comparison = {}
    counts = Counter()
    for c, ids in counties.items():
        a = geo[c][1]
        (reference,) = refs["counties"][c]["rates"]
        require(
            [x * 12 for x, pid in region[a]] == reference, "VA area reference mismatch"
        )
        county = rank(ids, a, rates, plans)
        whole = rank(ids - partial[c], a, rates, plans)
        comparison[c] = {
            "area": a,
            "county_including_partials": county,
            "county_without_partials": whole,
        }
        for i, metal in enumerate(("bronze", "silver")):
            counts[metal + "_differs"] += int(county[i][0] != region[a][i][0])
            counts[metal + "_area_plan_absent"] += int(region[a][i][1] not in ids)
            counts[metal + "_partial_sensitive"] += int(county[i][0] != whole[i][0])
    require(
        sum(x["new_counties"] for x in summary.values()) == 4356,
        "VA newly corroborated universe",
    )
    return {
        "private": True,
        "year": 2027,
        "verified_premium_schedules": 0,
        "approved_averages": approved,
        "scc_url": URL,
        "pins": {str(k): v for k, v in PINS.items()},
        "urr": SOURCE[RAW / "urr2027.zip"],
        "missing_from_preliminary": sorted(filings.keys() - plans.keys()),
        "new_scope": summary,
        "age_bands": AGES,
        "diagnostics": details,
        "reference_differences": counts,
        "area_age40": region,
        "county_age40": comparison,
        "limits": [
            "SCC approvals are carrier averages. Preliminary CMS age schedules and URR model differences do not establish approved plan premiums.",
            "Area-wide age-40 minimum Bronze and second Silver match references. County ranks omit CareFirst and are sensitivity tests only. Neither rank is an eligibility determination or tax-credit benchmark.",
            "All 51 age bands remain required even when a curve test isolates a discrepancy. No tobacco or household rates inferred.",
        ],
    }


def main():
    result = compare()
    with reservation(5_000_000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="va-rates-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        output = folder / "review.json"
        output.write_text(json.dumps(result, sort_keys=True))
        print(output, hashfile(output))
        print(result["new_scope"], result["reference_differences"])


if __name__ == "__main__":
    main()

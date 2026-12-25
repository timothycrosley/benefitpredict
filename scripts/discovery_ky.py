"""Review CMS Q1 2027 preliminary Plan Finder records offline. No candidate writes."""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .national import SITE, STATES
    from .national_carriers import KY, VA, VA_DIGEST
else:
    from national import SITE, STATES
    from national_carriers import KY, VA, VA_DIGEST

SOURCE = "https://downloads.cms.gov/files/2026-10-20-synthesis.zip"
SHA = "6852b4888639f26b078af712da05c22c9527eddc25dfe416fa5fbb13d1925887"
SCOPE = ("KY", "IL", "VA", "ME", "MA", "MN", "CT", "NM", "NJ", "NV", "PA")
VA_GUIDE = SITE / "premiums/VA2027.json"
VA_SHA = "76057f2efa8bc97f5e970a010d976410fcdc1fb83e84ca5617f378f6aa6bb310"
CHO = "https://www.coverme.gov/cho"
PLAN = "state year issuer hios_id product network service_area name metal plan_type exchange validation published effective expiration"
OFFER = "state year issuer hios_id network service_area county rating_area partial zips"
ZIP_FIELD = "Service Area Zip Code (s) "
ON = {"On the Exchange", "Both"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def rows(rbis, table, hashes):
    """Read only a small metadata member at a time, checking both ZIP layers."""
    name = f"RBIS.{table}_20261020163407"
    with ZipFile(io.BytesIO(rbis.read(name + ".zip"))) as inner:
        data = inner.read(name + ".dat")
    hashes[name] = hashlib.sha256(data).hexdigest()
    reader = csv.DictReader(
        io.StringIO(data.decode()), delimiter="|", quoting=csv.QUOTE_NONE
    )
    for r in reader:
        require(
            None not in r and None not in r.values(),
            f"Malformed {table} line {reader.line_num}",
        )
        yield r


def plans(records, states):
    result, held = {}, []
    for r in records:
        pid = r["HIOS Plan ID"]
        state = pid[5:7]
        exchange = r[r"QHP\Non QHP"]
        if not (
            state in states
            and r["Market Coverage"] == "Individual"
            and r["Dental Only Plan"] == "No"
            and exchange in ON
            and r["Plan Effective Date"].startswith("2027-")
        ):
            continue
        row = dict(
            zip(
                PLAN.split(),
                [
                    state,
                    "2027",
                    pid[:5],
                    pid,
                    r["HIOS Product ID"],
                    r["Network ID"],
                    r["Service Area ID"],
                    r["Plan Marketing Name"],
                    r["Level of Coverage"],
                    r["Plan Type"],
                    exchange,
                    r["Life Cycle Status Name"].strip(),
                    r["Plan Published Indicator"],
                    r["Plan Effective Date"],
                    r["Plan Expiration Date"],
                ],
                strict=True,
            )
        )
        reason = None
        if pid.startswith("33653ME"):
            reason = "Community Health Options withdrawal"
        elif row["published"] != "Yes":
            reason = "unpublished"
        elif (row["effective"], row["expiration"]) != ("2027-01-01", "2027-12-31"):
            reason = "nonannual"
        elif row["validation"] not in {
            "Published",
            "System Validated",
            "Issuer Validated",
        }:
            reason = "unreviewed lifecycle"
        if reason:
            held.append(dict(row, reason=reason))
            continue
        require(
            re.fullmatch(r"\d{5}[A-Z]{2}\d{7}", pid)
            and row["product"] == pid[:10]
            and re.fullmatch(state + r"N\d{3}", row["network"])
            and re.fullmatch(state + r"S\d{3}", row["service_area"])
            and pid not in result,
            f"Ambiguous or invalid plan {pid}",
        )
        result[pid] = row
    return result, held


def normalize(name):
    return re.sub(r"[. ']", "", name.upper().removesuffix(" COUNTY").replace("Ñ", "N"))


def geography(ratings, counties):
    """Validate 2027 county FIPS and ZIP3 rating rules against local geography."""
    names = defaultdict(dict)
    rates, prefixes = {}, {}
    lookup = {STATES[s]: s for s in counties}
    for r in ratings:
        st = lookup.get(r["State"])
        if not st or r["Market"] != "Individual":
            continue
        fips, area = r["FIPS"], r["Rating Area ID"]
        if st == "MA":
            prefix = r["Three Digit Zip"]
            require(
                not fips and re.fullmatch(r"\d{3}", prefix) and prefix not in prefixes,
                "MA ZIP3",
            )
            prefixes[prefix] = area
        elif (st, fips, r["County"]) != ("VA", "51515", "BEDFORD CITY"):
            # CMS also lists the former independent city. Never expand it as a county.
            key = normalize(r["County"])
            require(
                fips in counties[st]
                and area == counties[st][fips][1]
                and fips not in rates
                and key not in names[st],
                f"Rating area mismatch {st} {fips}",
            )
            rates[fips] = area
            names[st][key] = fips
    for st, records in counties.items():
        for fips, (name, area, *_) in records.items():
            if st == "MA":
                require(prefixes and area == prefixes, "Incomplete MA rating ZIPs")
                rates[fips] = ""
            require(
                fips in rates and names[st].setdefault(normalize(name), fips) == fips,
                f"County mismatch {fips}",
            )
    return names, rates, prefixes


def partial_zips(issuer, entries, va):
    """The CMS ZIP column is repeated at area scope, even for whole counties."""
    raw = {r[ZIP_FIELD] for r in entries.values()}
    partial = {f for f, r in entries.items() if r["Partial County"] == "Yes"}
    require(
        len(raw) == 1
        and all(r["Partial County"] in {"Yes", "No"} for r in entries.values()),
        "Inconsistent area flags",
    )
    (value,) = raw
    if not partial:
        require(not value, "Unexpected ZIPs on full area")
        return {}
    require(re.fullmatch(r"\d{5}(,\d{5})*", value), "Invalid area ZIPs")
    zips = value.split(",")
    if issuer in {"88380", "95185"}:
        carrier = {
            "88380": "HealthKeepers",
            "95185": "Kaiser Foundation Health Plan of the Mid-Atlantic States",
        }[issuer]
        by_county = {}
        for f in partial:
            (local,) = [
                c["zips"]
                for c in va[f]["carriers"]
                if c["name"] == carrier and c.get("zips")
            ]
            require(len(local) == len(set(local)), f"Duplicate county ZIP {f}")
            by_county[f] = sorted(local)
        require(
            Counter(zips) == Counter(z for group in by_county.values() for z in group),
            "VA ZIP mismatch",
        )
        return by_county
    require(
        len(partial) == 1 and len(zips) == len(set(zips)),
        "Cannot assign service ZIPs to counties",
    )
    return {next(iter(partial)): sorted(zips)}


def resolve(issuer, state, records, counties, names, va):
    if any(r["State"] == "Yes" for r in records):
        (r,) = records
        require(
            not r["County Name"] and not r[ZIP_FIELD] and r["Partial County"] == "No",
            "Mixed statewide area",
        )
        return {f: [] for f in counties[state]}
    entries = {}
    for r in records:
        fips = names[state][normalize(r["County Name"])]
        require(r["State"] == "No" and fips not in entries, f"Invalid county {fips}")
        entries[fips] = r
    zips = partial_zips(issuer, entries, va)
    return {f: zips.get(f, []) for f in entries}


def write(folder, filename, fields, records):
    with (folder / filename).open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fields.split(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def verify_kentucky(filings, selected, offers):
    """Compare county and network joins to independent KY filing evidence."""
    source = SITE / "premiums/KY2027.json"
    require(
        digest(filings)
        == "4746eb7323d56b689d19451331a76a76278b81768ef28a36946d8ab8bc3ffde4"
        and digest(source)
        == "3eedfc10cbd7e2b3034d65dc17ecab0eea801cda50fed5442da708b169c48995",
        "Review revised KY evidence",
    )
    lookup = json.loads(filings.read_bytes())
    guides = json.loads(source.read_bytes())["counties"]
    ids = {pid for pid, r in selected.items() if r["state"] == "KY"}
    require(ids == lookup.keys() and len(ids) == 84, "KY plan roster")
    for pid in ids:
        plan, filing = selected[pid], lookup[pid]
        require(
            plan["name"].replace("$0 Rx Options", "0 Rx Options") == filing["name"]
            and plan["metal"].removeprefix("Expanded ") == filing["metal"]
            and plan["issuer"] == filing["issuer"],
            f"KY filing mismatch {pid}",
        )
        if plan["issuer"] == "36239":
            expected = {
                "KYN006": "Pathway HMO",
                "KYN001": "Pathway HMO",
                "KYN007": "Pathway Transition HMO",
                "KYN002": "Pathway Transition HMO",
            }
            require(
                filing["network"] == expected[plan["network"]],
                f"KY Anthem network {pid}",
            )
        else:
            require(
                plan["network"] == "KYN001"
                and filing["base_sbc"]
                == f"https://api.centene.com/SBC/2027/{pid}-01.pdf",
                f"KY Ambetter SBC {pid}",
            )
    by_county = defaultdict(Counter)
    for r in offers:
        if r["state"] == "KY":
            require(not r["partial"], "Review new KY ZIP restrictions")
            by_county[r["county"]][lookup[r["hios_id"]].get("network", "Ambetter")] += 1
    require(by_county.keys() == guides.keys(), "KY county roster")
    for county, guide in guides.items():
        carriers = guide["carriers"]
        transition = any("Transition" in c.get("network", "") for c in carriers)
        ambetter = any(c["name"].startswith("Ambetter") for c in carriers)
        require(
            by_county[county]
            == Counter(
                {
                    "Pathway HMO": 14,
                    "Pathway Transition HMO": 12 * transition,
                    "Ambetter": 22 * ambetter,
                }
            ),
            f"Review KY map {county}",
        )
    return {
        "filings_sha256": digest(filings),
        "guide_sha256": digest(source),
        "issuer_map": KY,
        "plans": len(ids),
        "counties": len(guides),
    }


def compare_kentucky(rates_path, filings_path, offers):
    """Compare full sticker premiums, never substitute modeled or reference rates."""
    filings = json.loads(filings_path.read_bytes())
    guide = json.loads((SITE / "premiums/KY2027.json").read_bytes())
    ages = ["0-14", *map(str, range(15, 64)), "64 and over"]
    factors = dict(zip(ages, guide["curve"], strict=True))
    rates = {}
    with rates_path.open() as file:
        for r in csv.DictReader(file):
            if r["state"] == "KY":
                key = r["hios_id"], r["area"], r["age_band"]
                require(
                    key not in rates and int(r["monthly_cents"]) > 0,
                    f"Invalid KY rate {key}",
                )
                rates[key] = int(r["monthly_cents"])
    schedules = {(r["hios_id"], r["rating_area"]) for r in offers if r["state"] == "KY"}
    require(
        rates.keys() == {(p, a, b) for p, a in schedules for b in ages},
        "KY rate key mismatch",
    )
    urr = defaultdict(list)
    curve = defaultdict(list)
    for (pid, area, age), price in rates.items():
        plan = filings[pid]
        base = Decimal(plan["base"]) * Decimal(plan["area_factors"][area])
        estimate = (base * factors[age] / 10).to_integral_value(rounding=ROUND_HALF_UP)
        urr[pid[:5]].append(price - int(estimate))
        curve[pid[:5]].append(
            price - (rates[pid, area, "21"] * factors[age] + 500) // 1000
        )
    counties = defaultdict(lambda: defaultdict(list))
    for r in offers:
        if r["state"] == "KY":
            pid = r["hios_id"]
            counties[r["county"]][filings[pid]["metal"]].append(
                rates[pid, r["rating_area"], "40"]
            )
    diff = defaultdict(list)
    for fips, row in guide["counties"].items():
        (ref,) = row["rates"]
        for i, metal in enumerate(("Bronze", "Silver")):
            diff[metal].append(sorted(counties[fips][metal])[i] * 12 - ref[i])

    def summary(series):
        return {
            k: {
                "rows": len(v),
                "min_cents": min(v),
                "max_cents": max(v),
                "exact": v.count(0),
            }
            for k, v in sorted(series.items())
        }

    return {
        "rates_sha256": digest(rates_path),
        "schedules": len(schedules),
        "monthly_minus_urr_model": summary(urr),
        "monthly_minus_age21_curve": summary(curve),
        "annual_age40_minus_reference": summary(diff),
    }


def review(archive, output, states=SCOPE, kentucky_filings=None, kentucky_rates=None):
    require(states and set(states) <= set(SCOPE), "Unreviewed state")
    require(digest(archive) == SHA and digest(VA_GUIDE) == VA_SHA, "Source changed")
    files = {st: SITE / "data" / f"{st}.json" for st in states}
    counties = {st: json.loads(p.read_bytes()) for st, p in files.items()}
    va = json.loads(VA_GUIDE.read_bytes())["counties"]
    hashes = {}
    with (
        ZipFile(archive) as root,
        root.open("2026-10-20-RBIS.zip") as raw,
        ZipFile(raw) as rbis,
    ):
        selected, held = plans(rows(rbis, "INSURANCE_PLAN", hashes), states)
        areas = defaultdict(list)
        for r in rows(rbis, "ISSUER_SERVICE_AREA", hashes):
            if r["Market"] == "Individual" and r["Service Area ID"][:2] in states:
                areas[r["HIOS Issuer ID"], r["Service Area ID"]].append(r)
        names, rates, prefixes = geography(
            rows(rbis, "STATE_RATING_AREA", hashes), counties
        )
    keys = {(r["issuer"], r["service_area"]) for r in selected.values()}
    require(keys <= areas.keys(), "Plan without issuer service area")
    resolved = {
        (i, a): resolve(i, a[:2], areas[i, a], counties, names, va) for i, a in keys
    }
    offers = []
    for pid, row in sorted(selected.items()):
        for fips, zips in sorted(resolved[row["issuer"], row["service_area"]].items()):
            offers.append(
                {
                    **{k: row[k] for k in OFFER.split()[:6]},
                    "county": fips,
                    "rating_area": rates[fips],
                    "partial": int(bool(zips)),
                    "zips": " ".join(zips),
                }
            )
    counts = {}
    for st in states:
        p = [r for r in selected.values() if r["state"] == st]
        o = [r for r in offers if r["state"] == st]
        counts[st] = {
            "plans": len(p),
            "offerings": len(o),
            "counties": len({r["county"] for r in o}),
            "networks": len({(r["issuer"], r["network"]) for r in p}),
            "partial": sum(r["partial"] for r in o),
            "held": dict(Counter(r["reason"] for r in held if r["state"] == st)),
        }
    ky = (
        verify_kentucky(kentucky_filings, selected, offers)
        if kentucky_filings
        else None
    )
    if kentucky_rates:
        require(ky is not None, "Supply --kentucky-filings alongside rates")
        ky["premiums"] = compare_kentucky(kentucky_rates, kentucky_filings, offers)
    output.mkdir(parents=True, exist_ok=False)
    write(output, "plans.csv", PLAN, [selected[k] for k in sorted(selected)])
    write(output, "held.csv", PLAN + " reason", held)
    write(output, "offerings.csv", OFFER, offers)
    write(
        output,
        "rating_zip3.csv",
        "state zip3 rating_area",
        (
            {"state": "MA", "zip3": k, "rating_area": v}
            for k, v in sorted(prefixes.items())
        ),
    )
    manifest = {
        "source": SOURCE,
        "retrieved": "2026-12-25",
        "sha256": SHA,
        "members": hashes,
        "geography_sha256": {k: digest(v) for k, v in files.items()},
        "va_guide": VA,
        "va_pdf_sha256": VA_DIGEST,
        "va_guide_sha256": VA_SHA,
        "me_hold": CHO,
        "status": "Preliminary Q1 2027 Plan Finder. Verify with exchanges before integration.",
        "counts": counts,
        "files": {p.name: digest(p) for p in sorted(output.glob("*.csv"))},
    }
    if ky:
        manifest["kentucky"] = ky
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--states", nargs="+", choices=SCOPE, default=SCOPE)
    parser.add_argument("--kentucky-filings", type=Path)
    parser.add_argument("--kentucky-rates", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            review(
                args.archive,
                args.output,
                args.states,
                args.kentucky_filings,
                args.kentucky_rates,
            ),
            indent=2,
        )
    )

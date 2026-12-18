"""Import CMS national quality units and WA standardized coverage examples.

Run without arguments to refresh or with --check to audit the checked-in snapshot.
See marketplace.md for methodology and release checks.
"""

import argparse
import csv
import hashlib
import io
import json
import re
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from benefitpredict.regions.wa import wa_data_root

DATA = wa_data_root() / "king/data"
SNAPSHOT = DATA / "marketplace.json"
SOURCES = {
    "qrs2026": "https://www.cms.gov/files/zip/qrs-nationwide-puf-py2026.zip",
    "qrs2027": "https://www.cms.gov/media/682166",
    "survey2026": "https://www.cms.gov/files/zip/enrollee-survey-puf-py2026.zip",
    "survey2027": "https://www.cms.gov/media/682176",
    "wa2026": "https://www.cms.gov/files/zip/washingtonsbepuf2026.zip",
}
QUESTIONS = {
    "quick": "GETCAREQUICK", "needed": "GETNEEDEDCARE", "specialist": "GOT_SPECIALIST_CARE",
    "service": "CUSTOMERSERVICE", "drugCost": "GOT_INFO_PAY_RX",
}
CASES = {"baby": "HAVING A BABY", "diabetes": "HAVING DIABETES", "fracture": "HAVING SIMPLE FRACTURE"}
CSR = {"04": "73", "05": "87", "06": "94"}
LIMITS = {"Chiropractic Care": "chiro", "Outpatient Rehabilitation Services": "pt"}
# Retain filed totals, including anomalies, for manual review. No silent correction.
REVIEW = {"49831WA1940003-01/baby": 50, "49831WA1940003-03/baby": 50,
          "61836WA0050007-01/baby": 30, "49831WA1940004-06/fracture": 10}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(mapping, key, value):
    require(key not in mapping, f"Duplicate {key}")
    mapping[key] = value


def csv_rows(archive, prefix):
    name, = [n for n in archive.namelist() if Path(n).name.startswith(prefix) and n.endswith(".csv")]
    with archive.open(name) as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="cp1252", newline=""))
        for row in reader:
            # WA 2026 uses a double space in one diabetes column.
            yield {" ".join(k.split()): v.strip() for k, v in row.items()}


def spreadsheet(archive, year):
    """The survey public file is a single OOXML worksheet with sparse cells."""
    name, = [n for n in archive.namelist() if n.endswith(f"{year}-QHPEnrolleeSurvey-PUF.xlsx")]
    with zipfile.ZipFile(io.BytesIO(archive.read(name))) as z:
        strings = ["".join(s.itertext()) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        columns = {}
        with z.open("xl/worksheets/sheet1.xml") as f:
            for _, row in ET.iterparse(f):
                if not row.tag.endswith("}row"):
                    continue
                values = {}
                for cell in row.findall("{*}c"):
                    v = cell.findtext("{*}v")
                    if v is not None:
                        values[cell.get("r").rstrip("0123456789")] = strings[int(v)] if cell.get("t") == "s" else v
                row.clear()
                if not columns:
                    columns = values
                    require({"REPORTING_UNIT_ID", "RESPONSE_RATE", "N_COMPLETED_SURVEYS",
                             *(q + "_SCORE_ADJ" for q in QUESTIONS.values())} <= set(columns.values()), "Survey schema changed")
                elif values:
                    yield {columns[k]: v for k, v in values.items() if k in columns}


def survey_data(archive, year):
    results = {}
    for row in spreadsheet(archive, year):
        key = row["REPORTING_UNIT_ID"]
        if "-WA-" not in key:
            continue
        scores = {name: round(float(row[q + "_SCORE_ADJ"]), 2) if row.get(q + "_SCORE_ADJ") else None
                  for name, q in QUESTIONS.items()}
        unique(results, key, {"year": year, "completed": int(row["N_COMPLETED_SURVEYS"]),
                              "response": float(row["RESPONSE_RATE"].removesuffix("%")), "scores": scores})
    return results


def stars(value):
    if value in ("NG", "CSR-I", ""):
        return None
    require(value in "12345" and len(value) == 1, f"Unexpected CMS rating {value}")
    return int(value)


def quality_data(archive, surveys, year):
    units = {}
    for row in csv_rows(archive, f"PY{year}"):
        if row["State"] != "WA":
            continue
        issuer = row["Issuer_Id" if year == 2026 else "Issuer_ID"]
        key = f"{issuer}-WA-{row['Plan_Type']}"
        suffix = "_rate" if year == 2026 else "_rating"
        ratings = [stars(row[col + suffix]) for col in ("Global", "S1", "S2", "S3")]
        unique(units, key, {"ratings": ratings, "survey": surveys.get(key)})
    return units


def type_source(plan):
    """Individually reviewed 2027 SBCs and booklets. Never infer from last year."""
    pid = plan["id"]
    if pid in {"38498WA032" + s for s in ("0001", "0003", "0010", "0011", "0012", "0013", "0014", "0015", "0016", "0017")}:
        return "EPO", plan["summary"]
    if pid in {"23371WA1760001", "23371WA1760003", "23371WA1780003", "23371WA1780004",
               "23371WA1940001", "23371WA1940002", "23371WA1940003", "23371WA1940004"}:
        return "EPO", ("https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/"
                       f"health-plan-documents/summary-of-benefits/nw/individual-family/2027/{pid}-01-en-2027.pdf")
    if pid in {"49831WA194" + s for s in ("0001", "0003", "0005", "0006", "0007", "0009")}:
        return "EPO", plan["source"]
    if pid in {"61836WA005" + s for s in ("0008", "0016", "0017", "0018", "0022", "0023", "0036", "0037", "0038")}:
        return "HMO", f"https://api.centene.com/SBC/2027/{pid}-01.pdf"
    if pid in {"80473WA100" + s for s in ("0002", "0005", "0006", "0011")}:
        return "HMO", ("https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/"
                       f"health-plan-documents/summary-of-benefits/wa/individual-family/2027/{pid}-01-en-2027.pdf")
    if pid in ("87718WA2170004", "87718WA2170028"):
        code = "WMW30942" if pid.endswith("0004") else "WMW30973"
        return "EPO", f"https://apis.regence.com/v1/publicdocuments/sales/individual/productId/{code}/docType/SM/pdf/SBC?brand=blu"
    chpw = {"18581WA0140001": "Complete_Gold", "18581WA0140003": "Bronze", "18581WA0140004": "Vital_Gold"}
    if pid in chpw:
        return "EPO", ("https://individualandfamily.chpw.org/wp-content/uploads/cascade-select/content/plan/"
                       f"{plan['metal'].lower()}/CHPW_Individual_and_Family_CascadeSelect_SBC_{chpw[pid]}_2027.pdf")
    return None, None


def match_unit(units, pid, kind):
    if kind:
        exact = f"{pid[:5]}-WA-{kind}"
        return exact if exact in units else None
    candidates = [k for k in units if k.startswith(pid[:5] + "-WA-")]
    return candidates[0] if len(candidates) == 1 else None


def money(text):
    require(re.fullmatch(r"\$\d+(,\d{3})*", text), f"Unexpected CMS amount {text!r}")
    return int(text[1:].replace(",", ""))


def family(text):
    person, group = text.split(" per person | ")
    return [money(person), money(group.removesuffix(" per group"))]


def examples(archive, book):
    plans = {p["id"] for p in book["plans"]}
    variants, types = {}, {}
    for row in csv_rows(archive, "WAPlans"):
        pid, key = row["STANDARD COMPONENT ID"], row["PLAN ID"]
        if pid not in plans:
            continue
        require(row["BUSINESS YEAR"] == "2026" and row["STATE CODE"] == "WA" and key.startswith(pid + "-"), key)
        require(types.setdefault(pid, row["PLAN TYPE"]) == row["PLAN TYPE"], key)
        ded = row["TEHB DED INN TIER 1 INDIVIDUAL"] or row["MEHB DED INN TIER1 INDIVIDUAL"]
        rx = row["DEHB DED INN TIER1 INDIVIDUAL"]
        limits = {
            "deductible": [money(ded), *family(row["TEHB DED INN TIER 1 FAMILY"] or row["MEHB DED INN TIER1 FAMILY"])],
            "oop": [money(row["TEHB INN TIER 1 INDIVIDUAL MOOP"]), *family(row["TEHB INN TIER 1 FAMILY MOOP"])],
            "rx": [money(rx), *family(row["DEHB DED INN TIER1 FAMILY"])] if rx else [0, 0, 0],
        }
        cases = {name: [money(row[f"SBC {case} {col}"]) for col in ("DEDUCTIBLE", "COPAYMENT", "COINSURANCE", "LIMIT")]
                 for name, case in CASES.items()}
        unique(variants, key, {"limits": limits, "cases": cases, "visits": {}})
    for row in csv_rows(archive, "WABenefits"):
        key, name = row["PLAN ID"], row["BENEFIT NAME"]
        if key in variants and name in LIMITS:
            require(row["LIMIT UNIT"] == "Visit(s) per Year" and row["IS COVERED"] == "Yes", key)
            unique(variants[key]["visits"], LIMITS[name], int(row["LIMIT QUANTITY"]))
    return variants, types


def validate(data, catalog, *, county=False):
    for source, url in SOURCES.items():
        meta = data["sources"][source]
        require(meta["url"] == url and re.fullmatch("[a-f0-9]{64}", meta["sha256"]), source)
    counts = {}
    for year, book in catalog.items():
        known = {p["id"]: p for p in book["plans"]}
        refs, units = data["plans"][year], data["units"][year]
        require(set(refs) == set(known), f"Plan catalog changed in {year}")
        for key, unit in units.items():
            require(re.fullmatch(r"\d{5}-WA-(HMO|EPO|PPO|POS)", key), key)
            ratings = unit["ratings"]
            require(len(ratings) == 4 and all(n is None or type(n) is int and 1 <= n <= 5 for n in ratings), key)
            survey = unit["survey"]
            require(survey and survey["year"] == int(year) - 1 and survey["completed"] > 0 and 0 < survey["response"] <= 100, key)
            require(set(survey["scores"]) == set(QUESTIONS) and
                    all(n is None or 0 <= n <= 100 for n in survey["scores"].values()), key)
        for pid, ref in refs.items():
            require(ref["unit"] == match_unit(units, pid, ref["type"]), pid)
            if year == "2027":
                require((ref["type"], ref["source"]) == type_source(known[pid]), pid)
            else:
                require(ref["type"] in ("HMO", "EPO", "PPO") and ref["source"] == SOURCES["wa2026"], pid)
        linked = [r for r in refs.values() if r["unit"]]
        rated = sum(units[r["unit"]]["ratings"][0] is not None for r in linked)
        if not county:
            require((len(linked), rated) == {"2026": (56, 52), "2027": (45, 45)}[year], f"Review {year} CMS coverage change")
        counts[year] = {"plans": len(refs), "linked": len(linked), "rated": rated, "typeMatched": sum(bool(r["type"]) for r in linked)}

    # Compare the published terms against each catalog design, including
    # aggregate HSA deductibles, separate Rx tiers, and all CSR variants.
    old = catalog["2026"]
    expected, review = set(), {}
    for plan in old["plans"]:
        suffixes = ["01"] if plan["metal"] == "Catastrophic" else ["01", "02", "03"]
        if plan["metal"] == "Silver":
            suffixes.extend(CSR)
        for suffix in suffixes:
            key = plan["id"] + "-" + suffix
            expected.add(key)
            record = data["examples"][key]
            design_key = plan["design"]
            if level := CSR.get(suffix):
                design_key = f"silver{level}" if plan["csr"] == "standard" else f"{design_key}-{level}"
            design = old["designs"][design_key]
            combined = design["family"]
            ded, oop, rx = design["deductible"], design["oop_max"], design.get("rx_deductible", 0)
            limits = {"deductible": [ded, combined.get("perPersonDeductible", combined["deductible"]) if combined["aggregate"] else ded, combined["deductible"]],
                      "oop": [oop, oop, combined["oop"]], "rx": [rx, rx, combined["rxDeductible"]]}
            if suffix == "02":
                limits = {k: [0, 0, 0] for k in limits}
            require(record["limits"] == limits, f"{key} limit mismatch {record['limits']} vs {limits}")
            require(record["visits"] == design["visits"], f"{key} visit limits")
            require(set(record["cases"]) == set(CASES), key)
            for name, costs in record["cases"].items():
                require(len(costs) == 4 and all(type(x) is int and x >= 0 for x in costs), key)
                require(costs[0] <= limits["deductible"][0] + limits["rx"][0], f"{key} {name} deductible")
                excess = sum(costs[:3]) - limits["oop"][0]
                if excess > 0:
                    review[f"{key}/{name}"] = excess
    require(expected == set(data["examples"]) and (county or len(expected) == 235), "Review variant coverage")
    require(review == {k: v for k, v in REVIEW.items() if k.split("/")[0] in expected}, f"Review published examples above limits: {review}")
    return {**counts, "variants": len(expected), "examples": len(expected) * len(CASES), "aboveLimit": review}


def verify_county_filings(archive, catalogs):
    """Independently cross-check all local 2026 OIC products and premiums against CMS."""
    source = DATA.parents[3] / "src/benefitpredict/regions/wa/wa_filings_2026.json"
    rating_area = {}
    for product in json.loads(source.read_text())["plans"]:
        for number, region in product["areas"].items():
            for name in region["counties"]:
                slug = name.lower().replace(" ", "-")
                require(rating_area.setdefault(slug, number) == number, f"Inconsistent area for {name}")
    areas = {}
    for row in csv_rows(archive, "WAServiceAreas"):
        if row["DENTAL PLAN ONLY"] != "No" or row["MARKET COVERAGE"] != "Individual":
            continue
        area = areas.setdefault((row["ISSUER ID"], row["SERVICE AREA ID"]), set())
        if row["COVER ENTIRE STATE"] == "true":
            area.update(rating_area)
        else:
            require(row["PARTIAL COUNTY"] == "false", "Review partial county service area")
            area.add(row["COUNTY NAME"].lower().replace(" ", "-"))
    scope = {}
    for row in csv_rows(archive, "WAPlans"):
        if row["DENTAL ONLY PLAN"] == "No" and row["MARKET COVERAGE"] == "Individual":
            pid = row["STANDARD COMPONENT ID"]
            local = areas[row["ISSUER ID"], row["SERVICE AREA ID"]]
            require(scope.setdefault(pid, local) == local, f"{pid}: inconsistent service areas")
    rates = {}
    for row in csv_rows(archive, "WARates"):
        if row["PLAN ID"] in scope:
            key = (row["PLAN ID"], row["RATING AREA ID"], row["AGE"])
            unique(rates, key, float(row["INDIVIDUAL RATE"]))
    ages = ["0-14", *map(str, range(15, 64)), "64 and over"]
    for path, catalog in catalogs.items():
        slug = path.parent.parent.name
        plans = catalog["2026"]["plans"]
        require({p["id"] for p in plans} == {pid for pid, region in scope.items() if slug in region},
                f"{slug}: CMS 2026 service area mismatch")
        for plan in plans:
            key = plan["id"], f"Rating Area {rating_area[slug]}"
            require(plan["premiums"] == [rates[*key, age] for age in ages], f"{slug}: CMS premium mismatch {key}")


def build(catalog, folder=None, *, catalogs=None):
    result = {"sources": {}, "plans": {}, "units": {}}

    def archive(key):
        url = SOURCES[key]
        if folder:
            payload = (folder / (key + ".zip")).read_bytes()
        else:
            with urllib.request.urlopen(url, timeout=60) as f:
                payload = f.read()
        z = zipfile.ZipFile(io.BytesIO(payload))
        result["sources"][key] = {"url": url, "sha256": hashlib.sha256(payload).hexdigest(),
                                  "fileDate": max("%04d-%02d-%02d" % f.date_time[:3] for f in z.infolist() if not f.is_dir())}
        return z

    with archive("wa2026") as wa:
        if catalogs:
            verify_county_filings(wa, catalogs)
        result["examples"], types = examples(wa, catalog["2026"])
    for year, book in catalog.items():
        with archive("survey" + year) as survey, archive("qrs" + year) as qrs:
            units = quality_data(qrs, survey_data(survey, int(year) - 1), int(year))
        refs = result["plans"][year] = {}
        for plan in book["plans"]:
            pid = plan["id"]
            kind, source = (types[pid], SOURCES["wa2026"]) if year == "2026" else type_source(plan)
            refs[pid] = {"type": kind, "source": source, "unit": match_unit(units, pid, kind)}
        issuers = {pid[:5] for pid in refs}
        result["units"][year] = {k: u for k, u in units.items() if k[:5] in issuers}
    result["audit"] = validate(result, catalog, county=bool(catalogs))
    return result


def write_snapshot(path, snapshot):
    snapshot["checked"] = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(snapshot, f, separators=(",", ":"), sort_keys=True)
    Path(f.name).chmod(0o644)
    Path(f.name).replace(path)


def county_snapshot(data, catalog):
    """Preserve all reporting units for the county's issuers to detect ambiguous matches."""
    subset = {"sources": data["sources"], "plans": {}, "units": {}}
    for year, book in catalog.items():
        ids = {p["id"] for p in book["plans"]}
        issuers = {pid[:5] for pid in ids}
        subset["plans"][year] = {pid: data["plans"][year][pid] for pid in ids}
        subset["units"][year] = {k: u for k, u in data["units"][year].items() if k[:5] in issuers}
        if year == "2026":
            subset["examples"] = {k: v for k, v in data["examples"].items() if k.split("-")[0] in ids}
    subset["audit"] = validate(subset, catalog, county=True)
    return subset


def counties(archives=None, check=False):
    """Read CMS files once and validate every county before replacing any snapshots."""
    root = DATA.parents[1]
    names = json.loads((root / "data/filings.json").read_text())["counties"]
    paths = [root / name.lower().replace(" ", "-") / "data/plans.json" for name in names]
    require(len(paths) == 39, "Build all 39 county plan catalogs first")
    union = {year: {"plans": {}, "designs": {}} for year in ("2026", "2027")}
    catalogs = {}
    for path in paths:
        book = json.loads(path.read_text())
        catalogs[path.with_name("marketplace.json")] = book
        for year, group in book.items():
            union[year]["plans"].update({p["id"]: p for p in group["plans"]})
            union[year]["designs"].update(group["designs"])
    for group in union.values():
        group["plans"] = list(group["plans"].values())
    if check:
        full = {"plans": {}, "units": {}, "examples": {}}
        for path, book in catalogs.items():
            shard = json.loads(path.read_text())
            require(validate(shard, book, county=True) == shard["audit"], f"Stale audit in {path}")
            if path != SNAPSHOT:
                require(full.setdefault("sources", shard["sources"]) == shard["sources"], f"Mixed sources in {path}")

            full["examples"].update(shard["examples"])
            for key in ("plans", "units"):
                for year, rows in shard[key].items():
                    full[key].setdefault(year, {}).update(rows)
        audit = validate(full, union, county=True)
        for path, book in catalogs.items():
            if path == SNAPSHOT:
                continue
            shard = json.loads(path.read_text())
            shard.pop("checked")
            require(shard == county_snapshot(full, book), f"Inconsistent county slice in {path}")
    else:
        full = build(union, archives, catalogs=catalogs)
        audit = full["audit"]
    require(audit["variants"] == 319 and audit["examples"] == 957, "Review WA variant coverage")
    for year, counts in (("2026", (86, 79, 75, 79)), ("2027", (81, 74, 74, 42))):
        require(tuple(audit[year][k] for k in ("plans", "linked", "rated", "typeMatched")) == counts,
                f"Review WA {year} reporting units")
    if not check:
        slices = {path: county_snapshot(full, book) for path, book in catalogs.items() if path != SNAPSHOT}
        for path, data in slices.items():
            write_snapshot(path, data)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counties", action="store_true", help="Build all non-King county snapshots")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--archives", type=Path, help="Offline directory of <source key>.zip files")
    parser.add_argument("--output", type=Path, default=SNAPSHOT)
    args = parser.parse_args()
    if args.counties:
        if args.output != SNAPSHOT:
            parser.error("--counties writes in each county directory and cannot take --output")
        print(json.dumps(counties(args.archives, args.check), indent=2))
        return
    catalog = json.loads((DATA / "plans.json").read_text())
    if args.check:
        snapshot = json.loads(args.output.read_text())
        require(validate(snapshot, catalog) == snapshot["audit"], "Stale audit counts")
    else:
        snapshot = build(catalog, args.archives)
        write_snapshot(args.output, snapshot)
    print(json.dumps(snapshot["audit"], indent=2))


if __name__ == "__main__":
    main()

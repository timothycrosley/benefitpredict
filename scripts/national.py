"""Publish individual marketplace comparisons from public CMS files, grouped by county."""

import argparse
import csv
import hashlib
import html
import io
import json
import re
import shutil
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

if __package__:
    from .national_evidence import claims
else:
    from national_evidence import claims

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site/us"
CMS = "https://www.cms.gov"
GRA = CMS + "/cciio/programs-and-initiatives/health-insurance-market-reforms/{}-gra"
GAZ = "2025_Gaz_counties_national.zip"
STATES = dict(
    zip(
        [
            "AK",
            "AL",
            "AR",
            "AZ",
            "CA",
            "CO",
            "CT",
            "DC",
            "DE",
            "FL",
            "GA",
            "HI",
            "IA",
            "ID",
            "IL",
            "IN",
            "KS",
            "KY",
            "LA",
            "MA",
            "MD",
            "ME",
            "MI",
            "MN",
            "MO",
            "MS",
            "MT",
            "NC",
            "ND",
            "NE",
            "NH",
            "NJ",
            "NM",
            "NV",
            "NY",
            "OH",
            "OK",
            "OR",
            "PA",
            "RI",
            "SC",
            "SD",
            "TN",
            "TX",
            "UT",
            "VA",
            "VT",
            "WA",
            "WI",
            "WV",
            "WY",
        ],
        [
            "Alaska",
            "Alabama",
            "Arkansas",
            "Arizona",
            "California",
            "Colorado",
            "Connecticut",
            "District of Columbia",
            "Delaware",
            "Florida",
            "Georgia",
            "Hawaii",
            "Iowa",
            "Idaho",
            "Illinois",
            "Indiana",
            "Kansas",
            "Kentucky",
            "Louisiana",
            "Massachusetts",
            "Maryland",
            "Maine",
            "Michigan",
            "Minnesota",
            "Missouri",
            "Mississippi",
            "Montana",
            "North Carolina",
            "North Dakota",
            "Nebraska",
            "New Hampshire",
            "New Jersey",
            "New Mexico",
            "Nevada",
            "New York",
            "Ohio",
            "Oklahoma",
            "Oregon",
            "Pennsylvania",
            "Rhode Island",
            "South Carolina",
            "South Dakota",
            "Tennessee",
            "Texas",
            "Utah",
            "Virginia",
            "Vermont",
            "Washington",
            "Wisconsin",
            "West Virginia",
            "Wyoming",
        ],
        strict=True,
    )
)
SBE = [
    "CA",
    "CO",
    "CT",
    "DC",
    "GA",
    "ID",
    "IL",
    "KY",
    "ME",
    "MD",
    "MA",
    "MN",
    "NV",
    "NJ",
    "NM",
    "NY",
    "PA",
    "RI",
    "VT",
    "VA",
]
SERVICES = {
    "Primary Care Visit to Treat an Injury or Illness": "Primary care",
    "Specialist Visit": "Specialist",
    "Mental/Behavioral Health Outpatient Services": "Outpatient mental health",
    "Urgent Care Centers or Facilities": "Urgent care",
    "Emergency Room Services": "Emergency room",
    "Generic Drugs": "Generic drugs",
    "Preferred Generic Drugs": "Preferred generic drugs",
    "Non-Preferred Generic Drugs": "Non-preferred generic drugs",
    "Preferred Brand Drugs": "Preferred brand drugs",
    "Non-Preferred Brand Drugs": "Non-preferred brand drugs",
    "Specialty Drugs": "Specialty drugs",
    "Imaging (CT/PET Scans, MRIs)": "Imaging",
    "X-rays and Diagnostic Imaging": "X-rays",
    "Rehabilitative Occupational and Rehabilitative Physical Therapy": "Rehabilitative PT and OT",
    "Chiropractic Care": "Chiropractic care",
    "Durable Medical Equipment": "Medical equipment",
    "Acupuncture": "Acupuncture",
    "Laboratory Outpatient and Professional Services": "Lab tests",
    "Preventive Care/Screening/Immunization": "Eligible preventive care",
    "Well Baby Visits and Care": "Well-baby care",
    "Prenatal and Postnatal Care": "Prenatal and postnatal care",
    "Delivery and All Inpatient Services for Maternity Care": "Delivery and inpatient maternity care",
    "Outpatient Facility Fee (e.g., Ambulatory Surgery Center)": "Outpatient facility fee",
    "Outpatient Surgery Physician/Surgical Services": "Outpatient surgery professional fee",
    "Inpatient Hospital Services (e.g., Hospital Stay)": "Inpatient hospital stay",
    "Inpatient Physician and Surgical Services": "Inpatient physician and surgery fees",
    "Emergency Transportation/Ambulance": "Emergency ambulance",
    "Diabetes Education": "Diabetes education",
    "Nutritional Counseling": "Nutrition counseling",
    "Allergy Testing": "Allergy testing",
    "Chemotherapy": "Chemotherapy",
    "Dialysis": "Dialysis",
    "Infusion Therapy": "Infusion therapy",
    "Rehabilitative Speech Therapy": "Rehabilitative speech therapy",
    "Mental/Behavioral Health Inpatient Services": "Inpatient mental health",
    "Substance Abuse Disorder Outpatient Services": "Outpatient substance use treatment",
    "Substance Abuse Disorder Inpatient Services": "Inpatient substance use treatment",
    "Home Health Care Services": "Home health care",
}


BENEFIT_FILTERS = {
    "Routine Dental Services (Adult)": "Routine adult dental care",
    "Basic Dental Care - Adult": "Basic adult dental care",
    "Major Dental Care - Adult": "Major adult dental care",
    "Routine Eye Exam (Adult)": "Adult eye exams",
    "Hearing Aids": "Hearing aids",
    "Acupuncture": "Acupuncture",
    "Chiropractic Care": "Chiropractic care",
    "Infertility Treatment": "Infertility treatment",
    "Bariatric Surgery": "Bariatric surgery",
    "Routine Foot Care": "Routine foot care",
    "Diabetes Care Management": "Diabetes care management",
    "Nutritional Counseling": "Nutrition counseling",
}


def sources():
    yield (
        "transparency-in-coverage-puf.zip",
        "https://download.cms.gov/marketplace-puf/2027/transparency-in-coverage-puf.zip",
    )
    yield (
        GAZ,
        "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/"
        + GAZ,
    )
    yield "qrs2026.zip", CMS + "/files/zip/qrs-nationwide-puf-py2026.zip"
    yield "qrs2027.zip", CMS + "/media/682166"
    yield "urr.zip", CMS + "/files/zip/py2026-puf-20260327.zip"
    for state in STATES:
        if state != "WA":
            yield "gra/" + state.lower(), GRA.format(state.lower())
    for s in SBE:
        name = STATES[s].replace(" ", "").lower()
        file = {
            "IL": "illinois-sbe-qhp-puf.zip",
            "CA": "californiasbpuf2026.zip",
            "DC": "districtofcolumbiapuf2026.zip",
        }.get(s, name + "sbepuf2026.zip")
        yield file, CMS + "/files/zip/" + file
    for year in [2027, 2026]:
        for file in [
            "plan-attributes",
            "service-area",
            "rate",
            "benefits-and-cost-sharing",
            "network",
        ]:
            name = file + "-puf.zip"
            yield (
                ("" if year == 2027 else "old-") + name,
                f"https://download.cms.gov/marketplace-puf/{year}/{name}",
            )


def download(cache):
    for name, url in sources():
        dest = cache / name
        if dest.exists():
            continue
        dest.parent.mkdir(exist_ok=True, parents=True)
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as src, tmp.open("wb") as out:
            shutil.copyfileobj(src, out)
        tmp.replace(dest)


def rows(file, match="", delimiter=","):
    with zipfile.ZipFile(file) as z:
        (name,) = [
            n
            for n in z.namelist()
            if match in n.lower() and n.lower().endswith((".csv", ".txt"))
        ]
        data = z.read(name)
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252")
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        fields = [re.sub("[^a-z0-9]", "", f.lower()) for f in next(reader)]
        for row in reader:
            if row:
                yield dict(zip(fields, row, strict=True))


def clean(name):
    return re.sub(
        "[^a-z]", "", re.sub(r" (county|parish)$", "", name.lower().replace("ñ", "n"))
    ).replace("saint", "st")


def geography(cache):
    counties = defaultdict(dict)
    for r in rows(cache / GAZ, delimiter="|"):
        if r["usps"] in STATES:
            counties[r["usps"]][r["geoid"]] = r["name"]
    # CMS still rates CT by the eight historic counties.
    counties["CT"] = {
        f"09{i * 2 + 1:03}": n.replace("_", " ") + " County"
        for i, n in enumerate(
            [
                "Fairfield",
                "Hartford",
                "Litchfield",
                "Middlesex",
                "New_Haven",
                "New_London",
                "Tolland",
                "Windham",
            ]
        )
    }
    areas = {}
    for state, names in counties.items():
        if state == "WA":
            continue
        page = (cache / "gra" / state.lower()).read_text()
        table = re.search(r"<table\b.*?</table>", page, re.DOTALL | re.IGNORECASE)[0]
        ids, prefixes = {}, {}
        for tr in re.findall("<tr[^>]*>(.*?)</tr>", table, re.DOTALL | re.IGNORECASE):
            cells = [
                " ".join(html.unescape(re.sub("<[^>]+>", "", c)).split())
                for c in re.findall(
                    "<td[^>]*>(.*?)</td>", tr, re.DOTALL | re.IGNORECASE
                )
            ]
            if not cells or not (m := re.search(r"(\d+)$", cells[0])):
                continue
            if cells[1]:
                key = clean(cells[1])
                ids[
                    key
                    if state == "IN" and key == "vermillion"
                    else ALIASES.get(key, key)
                ] = m[1]
            else:
                prefixes[cells[2][:3]] = m[1]
        for fips, name in names.items():
            if state in ("AK", "MA") or fips == "06037":
                areas[fips] = prefixes
            elif clean(name) in ids:
                areas[fips] = ids.pop(clean(name))
            else:
                raise ValueError((state, fips, name))
        if ids:
            raise ValueError((state, ids))
    return counties, areas


# Spelling differences between the CMS tables and Census names.
ALIASES = {
    "sanbernadino": "sanbernardino",
    "heralson": "haralson",
    "vermillion": "vermilion",
    "kosclusko": "kosciusko",
    "deleware": "delaware",
    "davless": "daviess",
    "dubols": "dubois",
    "chautaugua": "chautauqua",
    "trail": "traill",
    "galia": "gallia",
}


def money(s):
    value = s.strip().replace("$", "").replace(",", "")
    return int(float(value)) if re.fullmatch(r"\d+(?:\.0+)?", value) else None


def family_limits(row, key, separate):
    """Read either split CMS fields or a state PUF's combined person | group field."""
    result = []
    for prefix in "md" if separate else "t":
        field = prefix + "ehb" + key
        pair = []
        for scope in ("person", "group"):
            split = field.replace("individual", "familyper" + scope)
            raw = row.get(split, row.get(field.replace("individual", "family"), ""))
            values = [
                money(part.strip().removesuffix(" per " + scope))
                for part in raw.lower().split("|")
                if part.strip().endswith(" per " + scope) or split in row
            ]
            pair.append(values[0] if len(values) == 1 else None)
        result.append(pair)
    return result


def examples(r):
    totals = []
    for case in ["havingababy", "havingdiabetes", "havingsimplefracture"]:
        parts = [
            money(r["sbc" + case + k])
            for k in ("deductible", "copayment", "coinsurance", "limit")
        ]
        totals.append(sum(parts) if None not in parts and any(parts) else None)
    return totals


def service_areas(records, counties):
    result = defaultdict(dict)
    for r in records:
        key = r["issuerid"], r["serviceareaid"]
        if r["coverentirestate"].lower() in ("yes", "true"):
            result[key].update(dict.fromkeys(counties[r["statecode"]], None))
        elif r["county"]:
            county = r["county"][-5:]
            if r["partialcounty"].lower() in ("yes", "true"):
                zips = re.findall(
                    r"\b\d{5}\b", r.get("zipcodes") or r.get("zipcode", "")
                )
                if not zips:
                    raise ValueError(key)
                result[key].setdefault(county, set()).update(zips)
            else:
                result[key][county] = None
    return result


def benefit_limits(row):
    """Keep the filing's units. Only visit counts can cap annual visit estimates."""
    info = {}
    if row.get("quantlimitonsvc") == "Yes":
        qty = money(row.get("limitqty", ""))
        unit = row.get("limitunit", "").strip()
        if qty and unit:
            info["quantity"] = qty
            info["unit"] = unit
        else:
            info["unspecified"] = True
    if row.get("isexclfrominnmoop") == "Yes":
        info["excluded"] = True
    return info


def individual_variant(r):
    return not (
        r["marketcoverage"] != "Individual"
        or r["dentalonlyplan"] != "No"
        or r["planid"][-2:] not in ("01", "04", "05", "06")
        or r["childonlyoffering"] == "Allows Child-Only"
        or re.search(r"child[ -]?only", r["planmarketingname"], re.IGNORECASE)
        or r["qhpnonqhptypeid"] not in ("Both", "On the Exchange")
    )


def read_plans(files, companies, counties, areas, year, federal, ratings, evidence):
    service = service_areas(files("service-area", "serviceareas"), counties)
    networks = {
        (r["issuerid"], r["networkid"]): r for r in files("network", "networks")
    }
    plans = {}
    variants = defaultdict(dict)
    locations = defaultdict(dict)
    for r in files("plan-attributes", "plans"):
        if not individual_variant(r):
            continue
        state, issuer, pid = r["statecode"], r["issuerid"], r["standardcomponentid"]
        if federal and year == 2026 and state != "OR":
            continue
        assert r["businessyear"] == str(year) and pid[5:7] == state
        name = (
            r.get("issuermarketplacemarketingname")
            or companies.get((state, issuer))
            or "Issuer " + issuer
        )
        suffix = r["planid"][-2:]
        network = networks.get((issuer, r["networkid"]), {})
        plan = {
            "id": pid,
            "name": r["planmarketingname"],
            "issuer": name,
            "type": r["plantype"],
            "metal": r["metallevel"],
            "network": network.get("networkname", ""),
            "examples": examples(r),
            "rating": ratings.get((year, state, issuer, r["plantype"])),
            "hsa": r["ishsaeligible"] == "Yes",
            "referral": r["isreferralrequiredforspecialist"],
            "rates": {},
            "benefits": {},
        }
        plan["family"] = {}
        for field, key in [
            ("ded", "dedinntier1individual"),
            ("max", "inntier1individualmoop"),
        ]:
            total, medical, drug = [money(r[k + "ehb" + key]) for k in "tmd"]
            plan[field] = [total] if total is not None else [medical, drug]
            plan["family"][field] = family_limits(r, key, total is None)
        for label, k in [
            ("Summary of benefits", "urlforsummaryofbenefitscoverage"),
            ("Drug list", "formularyurl"),
            ("Plan brochure", "planbrochure"),
        ]:
            if r[k].lower().startswith(("https://", "http://")):
                plan.setdefault("links", {})[label] = r[k]
        if year == 2027:
            plan["ehb"] = float(r["ehbpercenttotalpremium"])
            if pid in evidence:
                plan["claims"] = evidence[pid]
        if network.get("networkurl", "").startswith(("https://", "http://")):
            plan.setdefault("links", {})["Find providers"] = network["networkurl"]
        if suffix != "01":
            if year == 2027:
                assert plan["metal"] == "Silver"
                variants[pid][suffix] = {
                    key: plan[key]
                    for key in ["max", "ded", "family", "examples", "benefits", "hsa"]
                }
                variants[pid][suffix]["summary"] = plan.get("links", {}).get(
                    "Summary of benefits"
                )
            continue
        assert pid not in plans
        plans[pid] = plan
        entries = service[issuer, r["serviceareaid"]]
        if not entries:
            raise ValueError(pid)
        for fips, zips in entries.items():
            if fips not in counties[state]:
                raise ValueError((state, fips, pid))
            locations[fips][pid] = sorted(zips) if zips else None
    for pid, options in variants.items():
        assert set(options) == {"04", "05", "06"}
        plans[pid]["variants"] = options
    for r in files("benefits-and-cost-sharing", "benefit"):
        pid = r["standardcomponentid"]
        suffix = r["planid"][-2:]
        target = plans.get(pid) if suffix == "01" else variants.get(pid, {}).get(suffix)
        if not target:
            continue
        label = SERVICES.get(r["benefitname"])
        extra = BENEFIT_FILTERS.get(r["benefitname"])
        if extra and r["iscovered"] in {"Yes", "Covered"}:
            target.setdefault("includes", []).append(extra)
        if federal and label:
            parts = [r["copayinntier1"], r["coinsinntier1"]]
            cost = " + ".join(v for v in parts if v and v != "Not Applicable")
            if r["iscovered"] == "Not Covered":
                cost = "Not covered"
            if cost:
                target["benefits"][label] = cost
                if cost != "Not covered" and (info := benefit_limits(r)):
                    target.setdefault("limits", {})[label] = info
    for plan in plans.values():
        plan["includes"] = sorted(set(plan.get("includes", [])))
        for variant in plan.get("variants", {}).values():
            labels = sorted(set(variant.pop("includes", [])))
            if plan.get("limits") and "limits" not in variant:
                variant["limits"] = {}
            if labels != plan["includes"]:
                variant["includes"] = labels
    for r in files("rate", "rates"):
        pid = r["planid"]
        if pid not in plans:
            continue
        age = r["age"].replace("64 and over", "64")
        if age == "0-14":
            age = "14"
        if not age and pid[5:7] in ("NY", "VT"):
            age = "flat"
        area = r["ratingareaid"].split()[-1]
        rates = plans[pid]["rates"].setdefault(area, {})
        amount = round(float(r["individualrate"]) * 100)
        if amount <= 0:
            raise ValueError(pid)
        if age in rates and rates[age] != amount:
            raise ValueError((r, rates[age]))
        if age == "flat":
            tiers = [amount] + [
                round(float(r[k]) * 100)
                for k in (
                    "couple",
                    "primarysubscriberandonedependent",
                    "primarysubscriberandtwodependents",
                    "primarysubscriberandthreeormoredependents",
                    "coupleandonedependent",
                    "coupleandtwodependents",
                    "coupleandthreeormoredependents",
                )
            ]
            assert min(tiers) > 0
            rates["tiers"] = tiers
        rates[age] = amount
    for fips, entries in locations.items():
        area = areas[fips]
        options = sorted(set(area.values())) if isinstance(area, dict) else [area]
        records = []
        for pid, zips in sorted(entries.items()):
            plan = plans[pid]
            prices = {}
            for code in options:
                rates = plan["rates"].get(code, {})
                if rates:
                    prices[code] = (
                        rates["tiers"]
                        if "flat" in rates
                        else [rates[str(i)] for i in range(14, 65)]
                    )
            if not prices:
                print("missing rate", fips, pid, area, list(plan["rates"]))
            records.append(dict(plan, rates=prices, zips=zips))
        yield fips, records


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def quality_ratings(cache, years):
    ratings = {}
    for year in years:
        col = "globalrate" if year == 2026 else "globalrating"
        for row in rows(cache / f"qrs{year}.zip"):
            score = row[col]
            if score in {"1", "2", "3", "4", "5"}:
                ratings[year, row["state"], row["issuerid"], row["plantype"]] = int(
                    score
                )
    return ratings


def build(cache, out):
    counties, areas = geography(cache)
    companies = {
        (r["state"], r["issuerid"]): r["company"]
        for r in rows(cache / "urr.zip", "wksh1")
    }
    evidence = claims(cache)
    ratings = quality_ratings(cache, (2026, 2027))
    index = defaultdict(dict)
    generated = set()
    for name, url in sources():
        if not (
            "plan-attributes" in name
            or url.startswith(CMS + "/files/zip/")
            and "puf" in name
        ):
            continue
        federal = "plan-attributes" in name
        year = 2027 if name == "plan-attributes-puf.zip" else 2026

        def files(kind, match, federal=federal, name=name):
            if federal:
                return rows(cache / name.replace("plan-attributes", kind))
            return rows(cache / name, match)

        for fips, plans in read_plans(
            files, companies, counties, areas, year, federal, ratings, evidence
        ):
            state = plans[0]["id"][5:7]
            # Identical county listings share a static file, never a statewide download.
            key = hashlib.sha256(
                json.dumps([year, plans], sort_keys=True).encode()
            ).hexdigest()[:16]
            file = out / state / (key + ".json")
            if file not in generated:
                save(file, {"year": year, "plans": plans})
                generated.add(file)
            index[state][fips] = [counties[state][fips], areas[fips], key]
        print(name, sum(map(len, index.values())), flush=True)
    for state, names in counties.items():
        if state == "WA":
            continue
        if names.keys() != index[state].keys():
            raise ValueError((state, names.keys() - index[state].keys()))
        save(out / (state + ".json"), index[state])
    for file in out.glob("??/*.json"):
        if (
            file.parent.name in index
            and re.fullmatch("[a-f0-9]{16}", file.stem)
            and file not in generated
        ):
            file.unlink()
    save(
        out / "states.json",
        {k: [v, 2026 if k in SBE or k == "OR" else 2027] for k, v in STATES.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--out", type=Path, default=SITE / "data")
    args = parser.parse_args()
    if args.download:
        download(args.cache)
    build(args.cache, args.out)

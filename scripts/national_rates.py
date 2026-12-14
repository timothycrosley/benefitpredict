"""Build county product-level rate references from public commercial TiC data."""

import argparse
import csv
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile

import duckdb
from national_places import RAW, US, save, zip_info

from benefitpredict.carriers.ambetter import AmbetterWAAdapter
from benefitpredict.warehouse import run_rust_ingest

CODES = {
    "99213": ("Primary care", "Established visit · 99213"),
    "99203": ("Primary care", "New patient · 99203"),
    "99214": ("Specialist", "Established visit · 99214"),
    "99204": ("Specialist", "New patient · 99204"),
    "90834": ("Outpatient mental health", "45-minute therapy · 90834"),
    "90837": ("Outpatient mental health", "60-minute therapy · 90837"),
    "90791": ("Outpatient mental health", "Diagnostic evaluation · 90791"),
    "80053": ("Lab tests", "Metabolic panel · 80053"),
    "80061": ("Lab tests", "Lipid panel · 80061"),
    "85025": ("Lab tests", "Blood count · 85025"),
    "83036": ("Lab tests", "A1c · 83036"),
    "84443": ("Lab tests", "Thyroid test · 84443"),
    "73721": ("Imaging", "Knee MRI · 73721"),
    "73221": ("Imaging", "Shoulder MRI · 73221"),
    "72148": ("Imaging", "Lower back MRI · 72148"),
    "70551": ("Imaging", "Brain MRI · 70551"),
    "74177": ("Imaging", "Abdomen and pelvis CT with contrast · 74177"),
    "70450": ("Imaging", "Head CT without contrast · 70450"),
    "71046": ("X-rays", "Chest X-ray · 71046"),
    "73630": ("X-rays", "Foot X-ray · 73630"),
    "73130": ("X-rays", "Hand X-ray · 73130"),
    "72100": ("X-rays", "Lower back X-ray · 72100"),
    "90847": ("Outpatient mental health", "Family therapy with patient · 90847"),
    "90792": (
        "Outpatient mental health",
        "Psychiatric evaluation with medical services · 90792",
    ),
    "82306": ("Lab tests", "Vitamin D test · 82306"),
    "82607": ("Lab tests", "Vitamin B12 test · 82607"),
    "82728": ("Lab tests", "Ferritin test · 82728"),
    "81001": ("Lab tests", "Urinalysis with microscopy · 81001"),
    "87491": ("Lab tests", "Chlamydia test · 87491"),
    "87591": ("Lab tests", "Gonorrhea test · 87591"),
    "97161": (
        "Rehabilitative PT and OT",
        "Physical therapy evaluation, low complexity · 97161",
    ),
    "98941": ("Chiropractic care", "Spinal adjustment, 3–4 regions · 98941"),
    # Optional third column narrows the provider taxonomy without creating
    # a new benefit. For example, ECGs use diagnostic cost sharing.
    "93000": ("X-rays", "Electrocardiogram (ECG or EKG) · 93000", "Cardiology"),
    "93015": ("X-rays", "Exercise stress test · 93015", "Cardiology"),
    "93306": (
        "X-rays",
        "Heart ultrasound (echocardiogram) · 93306",
        "Echocardiography",
    ),
    "95806": ("X-rays", "Home sleep study · 95806", "Sleep testing"),
    "95810": ("X-rays", "Overnight sleep study · 95810", "Sleep testing"),
    "76700": ("X-rays", "Complete abdominal ultrasound · 76700", "Ultrasound"),
    "76770": ("X-rays", "Complete kidney and bladder ultrasound · 76770", "Ultrasound"),
    "76856": ("X-rays", "Complete pelvic ultrasound · 76856", "Ultrasound"),
    "76830": ("X-rays", "Transvaginal ultrasound · 76830", "Ultrasound"),
    "76536": ("X-rays", "Head and neck ultrasound · 76536", "Ultrasound"),
    "76642": ("X-rays", "Limited breast ultrasound · 76642", "Ultrasound"),
    "77066": ("X-rays", "Diagnostic mammogram, both breasts · 77066"),
    "77080": ("X-rays", "Bone density scan (DXA) · 77080"),
    "73562": ("X-rays", "Knee X-ray, three views · 73562"),
    "73030": ("X-rays", "Shoulder X-ray · 73030"),
    "73610": ("X-rays", "Ankle X-ray · 73610"),
    "72141": ("Imaging", "Neck MRI without contrast · 72141"),
    "71250": ("Imaging", "Chest CT without contrast · 71250"),
    "71260": ("Imaging", "Chest CT with contrast · 71260"),
    "70486": ("Imaging", "Face or sinus CT without contrast · 70486"),
    "70553": ("Imaging", "Brain MRI without and with contrast · 70553"),
    "72197": ("Imaging", "Pelvic MRI without and with contrast · 72197"),
    "72195": ("Imaging", "Pelvic MRI without contrast · 72195"),
    "74183": ("Imaging", "Abdominal MRI without and with contrast · 74183"),
    "99212": ("Primary care", "Brief established visit · 99212"),
    "99205": ("Specialist", "Complex new patient visit · 99205"),
    "99215": ("Specialist", "Complex established visit · 99215"),
    "90832": ("Outpatient mental health", "30-minute therapy · 90832"),
    "90846": ("Outpatient mental health", "Family therapy without patient · 90846"),
    "97810": (
        "Acupuncture",
        "Acupuncture, initial 15 minutes without stimulation · 97810",
    ),
    "98940": ("Chiropractic care", "Spinal adjustment, 1–2 regions · 98940"),
    "98942": ("Chiropractic care", "Spinal adjustment, 5 regions · 98942"),
    "80048": ("Lab tests", "Basic metabolic panel · 80048"),
    "80076": ("Lab tests", "Liver function panel · 80076"),
    "83540": ("Lab tests", "Serum iron · 83540"),
    "83550": ("Lab tests", "Iron binding capacity · 83550"),
    "84439": ("Lab tests", "Free T4 thyroid test · 84439"),
    "82570": ("Lab tests", "Urine creatinine · 82570"),
    "82043": ("Lab tests", "Urine albumin · 82043"),
    "85610": ("Lab tests", "Prothrombin time · 85610"),
    "86140": ("Lab tests", "C-reactive protein · 86140"),
    "85652": ("Lab tests", "Sedimentation rate · 85652"),
    "84153": ("Lab tests", "Total PSA · 84153"),
    "87086": ("Lab tests", "Urine culture · 87086"),
    "87880": ("Lab tests", "Rapid strep test · 87880"),
    "87635": ("Lab tests", "COVID-19 molecular test · 87635"),
    "87426": ("Lab tests", "COVID-19 antigen test · 87426"),
    "87804": ("Lab tests", "Influenza antigen test · 87804"),
    "36415": ("Lab tests", "Blood draw · 36415"),
    "87389": ("Lab tests", "HIV antigen and antibody test · 87389"),
    "86803": ("Lab tests", "Hepatitis C antibody test · 86803"),
    "45380": (
        "Outpatient surgery professional fee",
        "Diagnostic colonoscopy with biopsy, doctor only · 45380",
    ),
    "45385": (
        "Outpatient surgery professional fee",
        "Colonoscopy with snare removal, doctor only · 45385",
    ),
    "43239": (
        "Outpatient surgery professional fee",
        "Upper endoscopy with biopsy, doctor only · 43239",
    ),
    "43235": (
        "Outpatient surgery professional fee",
        "Upper endoscopy without biopsy, doctor only · 43235",
    ),
    "E0601": ("Medical equipment", "CPAP machine, one month of rental · E0601"),
    "E0470": (
        "Medical equipment",
        "Bilevel PAP without backup rate, one month of rental · E0470",
    ),
    "A7030": ("Medical equipment", "CPAP full face mask · A7030"),
    "A7031": ("Medical equipment", "CPAP full face mask cushion · A7031"),
    "A7032": ("Medical equipment", "CPAP nasal mask cushion · A7032"),
    "A7033": ("Medical equipment", "CPAP nasal pillows, one pair · A7033"),
    "A7034": ("Medical equipment", "CPAP nasal interface · A7034"),
    "A7035": ("Medical equipment", "CPAP headgear · A7035"),
    "A7037": ("Medical equipment", "CPAP tubing · A7037"),
    "A7038": ("Medical equipment", "CPAP disposable filter · A7038"),
    "A4604": ("Medical equipment", "CPAP heated tubing · A4604"),
    "A7046": ("Medical equipment", "CPAP humidifier water chamber · A7046"),
}


# Display suffixes distinguish the same CPT code in an urgent care center
# from an office. Never send these synthetic keys to a rate file reader.
URGENT = {
    code + "-UC": ("Urgent care", f"Urgent care, {visit} patient · {code}-UC")
    for code, visit in (("99203", "new"), ("99213", "established"))
}


def catalog_matches(codes):
    from national_uhc_rates import FACILITY

    return (
        CODES.keys() <= codes.keys() <= CODES.keys() | FACILITY.keys() | URGENT.keys()
    )


def rate_filter(*, kaiser=False, specialist_af=False, universal=False):
    # Match the exact setting and unit. Ambetter lists distinct prices by
    # location. Kaiser can include multiple settings in one schedule.
    office = "contains(places,'11')" if kaiser else "service_codes='11'"
    lab = "contains(places,'81')" if kaiser else "service_codes='81'"
    # BCBSND reports the specialty physician (AF) allowance for these
    # specialist visits. Never apply it to a primary care estimate.
    modifier = (
        "CASE WHEN billing_code IN ('99204','99214') THEN 'AF' ELSE '' END"
        if specialist_af
        else "''"
    )
    # CMS CSTM-00 means one price covers every place of service. Some
    # commercial schedules identify five-digit CPT as HCPCS Level I.
    any_place = "service_codes='CSTM-00'" if universal else "false"
    cpt = "billing_code_type='CPT'"
    if universal:
        cpt = f"({cpt} OR (billing_code_type='HCPCS' AND regexp_full_match(billing_code, '[0-9]{{5}}')))"
    allowed = ",".join(f"'{code}'" for code in CODES)
    return f"""
        billing_code in ({allowed}) AND (
          ({cpt} AND modifiers={modifier} AND
            CASE WHEN {any_place} THEN true WHEN billing_code in ('45380','45385','43239','43235')
              THEN (contains(places,'22') OR contains(places,'24')) AND NOT contains(places,'11')
              ELSE ({office} OR ({lab} AND billing_code LIKE '8%')) END)
          OR (billing_code_type='HCPCS' AND ({any_place} OR contains(places,'12')) AND
            ((billing_code LIKE 'A%' AND modifiers='NU') OR
             (billing_code LIKE 'E%' AND modifiers='RR')))
        )
    """


def registry(cache, raw):
    dest = cache / "npi.parquet"
    idx = {
        f: p.stem
        for p in (US / "data").glob("??.json")
        for f in json.loads(p.read_text())
    }
    postal, _ = zip_info(cache, raw, idx)
    tmp = dest.with_suffix(".csv")
    with ZipFile(raw / "nppes/nppes.zip") as z, tmp.open("w") as output:
        writer = csv.writer(output)
        writer.writerow(["npi", "state", "county", "city", "postal"])
        key = next(
            n for n in z.namelist() if re.fullmatch(r"npidata_pfile_\d+-\d+.csv", n)
        )
        with z.open(key) as src:
            reader = csv.reader(io.TextIOWrapper(src, encoding="utf-8-sig"))
            h = next(reader)
            assert h[32] == "Provider Business Practice Location Address Postal Code"
            for r in reader:
                county = postal.get((r[31], r[32][:5]))
                if county and not r[39] and r[30]:
                    writer.writerow([r[0], r[31], county, r[30], r[32][:5]])
    duckdb.sql(
        f"copy (select * from read_csv('{tmp}',header=true,all_varchar=true) order by state) to '{dest}' (format parquet)"
    )


def extract(path, folder, registry_file, state):
    stats = run_rust_ingest(path, folder, codes=list(CODES))
    if not stats["rate_rows"] or not stats["provider_rows"]:
        raise ValueError(path)
    # One observation per organization, locality and code. Exclude telehealth,
    # facility, modifier-only, technical-component and professional-only splits.
    data = duckdb.sql(f"""
        WITH groups AS (
          SELECT DISTINCT provider_group_id, business_name, county, city, postal
          FROM '{folder}/providers.parquet'
          JOIN '{registry_file}' USING(npi)
          WHERE state='{state}' AND length(business_name)>2
        ), rates AS (
          SELECT *,string_split(service_codes,',') places FROM '{folder}/rates.parquet'
        ), prices AS (
          SELECT county, business_name, city, postal, billing_code, median(negotiated_rate) amount
          FROM rates
          JOIN '{folder}/rate_providers.parquet' USING(rate_group_id)
          JOIN groups USING(provider_group_id)
          WHERE billing_class='professional' AND negotiated_type='negotiated'
            AND {rate_filter()}
            AND negotiated_rate between 1 and 10000
          GROUP BY ALL
        )
        SELECT county,business_name,city,postal,billing_code,round(amount,2)
        FROM prices ORDER BY 1,5,6,2,3,4
    """).fetchall()
    return stats["last_updated_on"], data


def summarize(prices):
    # Payer files can attach a schedule to thousands of NPIs. Never describe
    # these as clinics performing the procedure. Weight each billing group once.
    from collections import defaultdict
    from statistics import median

    result = {}
    for code, observations in prices.items():
        groups = defaultdict(list)
        for name, city, postal, amount in observations:
            groups[name].append(amount)
        values = sorted(median(v) for v in groups.values())
        result[code] = [
            round(median(values), 2),
            len(values),
            round(values[(len(values) - 1) // 4], 2),
            round(values[(len(values) - 1) * 3 // 4], 2),
        ]
    return result


def billing_groups(prices):
    # Deduplicate recurring schedules without aggregating across locations.
    by_site = {}
    for code, observations in prices.items():
        for name, city, postal, amount in observations:
            by_site.setdefault((name, city, postal), {})[code] = round(amount * 100)
    schedules = {}
    rows = []
    for site, rates in sorted(by_site.items()):
        key = tuple(sorted(rates.items()))
        rows.append([*site, schedules.setdefault(key, len(schedules))])
    return {"rows": rows, "schedules": [dict(schedule) for schedule in schedules]}


def build(cache, idx, download):
    import collections

    from national_asc import surgery_centers

    from benefitpredict.warehouse import download_mrf

    files = {}
    published = set()
    for entry in idx["reporting_structure"]:
        pids = {
            p["plan_id"]
            for p in entry["reporting_plans"]
            if p["plan_market_type"] == "individual"
            and p["plan_id_type"].lower() == "hios"
        }
        (state,) = {p[5:7] for p in pids}
        if state == "WA":
            continue
        (file,) = entry["in_network_files"]
        url = file["location"]
        if not re.fullmatch(
            r"https://(?:www\.)?centene.com/[-a-zA-Z0-9%_./]+\.json", url
        ):
            raise ValueError(url)
        path = cache / "pricing" / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        if not path.exists():
            raise FileNotFoundError(path)
        if state in files:
            raise ValueError(state)
        files[state] = (path, pids, url)
    for state, (path, pids, url) in sorted(files.items()):
        directory = json.loads((US / "data" / (state + ".json")).read_text())
        updated, prices = extract(
            path, cache / "pricing" / state, cache / "npi.parquet", state
        )
        local = collections.defaultdict(lambda: collections.defaultdict(list))
        for county, name, city, z, code, price in prices:
            local[county][code].append([name, city, z, price])
        for county, (_, _, key) in directory.items():
            plans = json.loads((US / "data" / state / (key + ".json")).read_text())[
                "plans"
            ]
            matches = sorted({p["id"][:10] for p in plans} & pids)
            if not matches or not local[county]:
                continue
            published.add(county)
            save(
                US / "prices/groups" / (county + ".json"), billing_groups(local[county])
            )
            save(
                US / "prices" / (county + ".json"),
                {
                    "date": updated,
                    "source": url,
                    "products": matches,
                    "prices": summarize(local[county]),
                },
            )
        print(state, len(prices), len(local), flush=True)
    save(
        US / "prices/index.json",
        {
            "codes": CODES,
            "counties": sorted(published),
            "surgeryCenters": surgery_centers(cache, files),
        },
    )
    for old in (US / "prices").glob("[0-9]????.json"):
        if old.stem not in published:
            old.unlink()
            (old.parent / "groups" / old.name).unlink(missing_ok=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    if not (args.cache / "npi.parquet").exists():
        registry(args.cache, args.raw)
    index = AmbetterWAAdapter().fetch_index(refresh=args.download)
    build(args.cache, index, args.download)

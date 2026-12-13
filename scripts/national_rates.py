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
}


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
        ), prices AS (
          SELECT county, business_name, city, postal, billing_code, median(negotiated_rate) amount
          FROM '{folder}/rates.parquet'
          JOIN '{folder}/rate_providers.parquet' USING(rate_group_id)
          JOIN groups USING(provider_group_id)
          WHERE billing_class='professional' AND negotiated_type='negotiated'
            AND modifiers='' AND billing_code_type='CPT'
            AND (service_codes='11' OR (service_codes='81' AND billing_code LIKE '8%'))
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
    save(US / "prices/index.json", {"codes": CODES, "counties": sorted(published)})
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

"""County price examples from Sanford individual-market Transparency in Coverage files.

The October index uses internal plan numbers, so publish only pooled county
benchmarks. Never infer a match to a marketplace plan or clinic.
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import duckdb
from national_rates import CODES, US, catalog_matches, rate_filter, save, summarize

from benefitpredict.warehouse import download_mrf, run_rust_ingest

PAGE = "https://www.sanfordhealthplan.com/transparency-in-coverage-rule"
ROOT = "https://downloads.sanfordhealthplan.com/"
PREFIX = r"\d{4}-\d\d-\d\d_SHP-SANFORD-HEALTH-PLAN"


def individual_files(index):
    if index["reporting_entity_name"] != "Sanford Health Plan":
        raise ValueError("Unexpected reporting entity")
    urls = set()
    for entry in index["reporting_structure"]:
        if not any(
            p["plan_market_type"] == "individual" for p in entry["reporting_plans"]
        ):
            continue
        for item in entry.get("in_network_files") or []:
            url = item["location"]
            if not re.fullmatch(
                re.escape(ROOT) + PREFIX + r"-\d+_in-network-rates\.json\.zip", url
            ):
                raise ValueError(url)
            urls.add(url)
    if not urls:
        raise ValueError("No individual rate schedules")
    return sorted(urls)


def observations(folder, cache):
    # Use the taxonomy of a provider attached to this rate in this county.
    # A group can have hundreds of NPIs. Give its distinct rates equal weight.
    with duckdb.connect() as con:
        con.execute(
            "CREATE TEMP TABLE code_types(billing_code VARCHAR, specialty VARCHAR)"
        )
        con.executemany(
            "INSERT INTO code_types VALUES (?,?)",
            [
                (code, info[2] if len(info) > 2 else info[0])
                for code, info in CODES.items()
            ],
        )
        return con.execute(
            f"""
          WITH local_providers AS (
            SELECT DISTINCT provider_group_id,tin,county,specialty
            FROM read_parquet(?) p JOIN read_parquet(?) n USING(npi) JOIN read_parquet(?) s USING(npi)
            WHERE state IN ('ND','SD') AND length(business_name)>2 AND length(tin)>0
          ), rates AS (
            SELECT *,string_split(service_codes,',') places FROM read_parquet(?)
            WHERE negotiated_type='negotiated' AND billing_class IN ('professional','both')
              AND negotiated_rate BETWEEN 1 AND 10000
          )
          SELECT county,tin,billing_code,median(DISTINCT negotiated_rate)
          FROM rates JOIN read_parquet(?) USING(rate_group_id)
          JOIN local_providers USING(provider_group_id) JOIN code_types USING(billing_code,specialty)
          WHERE {rate_filter(kaiser=True)}
          GROUP BY ALL ORDER BY 1,2,3
        """,
            [
                str(p)
                for p in [
                    folder / "providers.parquet",
                    cache / "npi.parquet",
                    cache / "specialties-v2.parquet",
                    folder / "rates.parquet",
                    folder / "rate_providers.parquet",
                ]
            ],
        ).fetchall()


def aggregate(schedules):
    by_group = defaultdict(list)
    for rows in schedules:
        for county, group, code, amount in rows:
            by_group[county, group, code].append(amount)
    local = defaultdict(lambda: defaultdict(list))
    for (county, group, code), values in by_group.items():
        local[county][code].append((group, "", "", median(values)))
    return {county: summarize(codes) for county, codes in local.items()}


def build(cache, download, site=US):
    root = cache / "sanford"
    root.mkdir(exist_ok=True, parents=True)
    page = root / "page"
    if download:
        download_mrf(PAGE, page, force=True)
    index_url = max(
        re.findall(re.escape(ROOT) + PREFIX + r"_index\.json\.zip", page.read_text())
    )
    index = root / index_url.split("/")[-1]
    if download:
        download_mrf(index_url, index)
    with ZipFile(index) as z:
        (member,) = z.namelist()
        urls = individual_files(json.loads(z.read(member)))
    schedules = []
    dates = set()
    for url in urls:
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        folder = root / path.name.removesuffix(".json.zip")
        stats = run_rust_ingest(path, folder, codes=list(CODES))
        if stats["reporting_entity_name"] != "Sanford Health Plan":
            raise ValueError(url)
        dates.add(stats["last_updated_on"])
        schedules.append(observations(folder, cache))
    (date,) = dates
    local = aggregate(schedules)
    if not local:
        raise ValueError("No related specialty prices")
    prices = site / "prices"
    target = prices / "sanford"
    catalog = json.loads((prices / "index.json").read_bytes())
    if not catalog_matches(catalog["codes"]):
        raise ValueError("Rebuild the rate catalog first")
    for county, summary in local.items():
        save(
            target / f"{county}.json",
            {"date": date, "index": index_url, "sources": urls, "prices": summary},
        )
    catalog["sanford"] = sorted(local)
    save(prices / "index.json", catalog)
    for old in target.glob("?????.json"):
        if old.stem not in local:
            old.unlink()
    print(len(local), "counties", sum(map(len, local.values())), "county prices")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    build(args.cache, args.download)

"""Join Kaiser commercial fee schedules to individual plan IDs and local billing groups."""

import argparse
import datetime
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import duckdb
from national_rates import CODES, US, billing_groups, rate_filter, save, summarize

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://healthy.kaiserpermanente.org/pricing/innetwork"
REGIONS = {
    "CO": {"CO"},
    "GA": {"GA"},
    "HI": {"HI"},
    "MA": {"VA", "MD", "DC"},
    "NC": {"CA"},
    "SC": {"CA"},
    "NW": {"OR"},
}
# California 2027 evidence of coverage, pp. 28-29. Tulare spans both regions.
# https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/eoc/ca/individual-family/2027/off-gold-0-30-ca-en.pdf#page=28
SOUTH = {"06025", "06029", "06037", "06059", "06065", "06071", "06073", "06111"}
TULARE = {
    "SC": ["93238", "93261"],
    "NC": ["93618", "93631", "93646", "93654", "93666", "93673"],
}


def ingest(archive, folder):
    try:
        return run_rust_ingest(archive, folder, codes=list(CODES))
    except subprocess.CalledProcessError as error:
        # The December Southern California file contains Windows-1252 names.
        if "invalid unicode code point" not in error.stderr:
            raise
    converted = folder / "converted.json"
    try:
        with ZipFile(archive) as z, converted.open("wb") as out:
            (member,) = z.namelist()
            with z.open(member) as src:
                while chunk := src.read(1 << 20):
                    out.write(chunk.decode("cp1252").encode("utf8"))
        return run_rust_ingest(converted, folder, codes=list(CODES))
    finally:
        converted.unlink(missing_ok=True)


def prices(
    folder,
    registry,
    state,
    *,
    specialist_af=False,
    derived=False,
    universal=False,
    fee_schedule=False,
    unspecified_place=False,
    unique_only=False,
    unique_clinicians=False,
):
    kind = "fee schedule" if fee_schedule else "derived" if derived else "negotiated"
    predicate = rate_filter(
        kaiser=True, specialist_af=specialist_af, universal=universal
    )
    unique = "HAVING count(distinct negotiated_rate)=1" if unique_only else ""
    if unique_clinicians and not unique_only:
        # A group can have a range of fees. An individual clinician needs a
        # single unambiguous price for the procedure at this location.
        unique = "HAVING NOT contains(business_name, ' · NPI ') OR count(distinct negotiated_rate)=1"
    if unspecified_place:
        # Reviewed Alliant professional records only. The reader has already
        # required outpatient or both. Missing POS is never an office match.
        predicate = """billing_code_type='CPT' AND billing_class='professional'
            AND modifiers='' AND service_codes=''"""
        unique = "HAVING count(distinct negotiated_rate)=1"
    # Kaiser lists multiple places of service per price. Use whole code tokens.
    return duckdb.sql(f"""
        WITH groups AS (
            SELECT DISTINCT provider_group_id,business_name,county,city,postal
            FROM '{folder}/providers.parquet' JOIN '{registry}' USING(npi)
            WHERE state='{state}' AND length(business_name)>2
        ), rates AS (
            SELECT *,string_split(service_codes,',') places FROM '{folder}/rates.parquet'
            WHERE negotiated_type='{kind}'
            AND billing_class IN ('professional','both') AND negotiated_rate BETWEEN 1 AND 10000
        )
        SELECT county,business_name,city,postal,billing_code,round(median(negotiated_rate),2)
        FROM rates JOIN '{folder}/rate_providers.parquet' USING(rate_group_id)
        JOIN groups USING(provider_group_id)
        WHERE {predicate}
        GROUP BY ALL {unique} ORDER BY 1,5,6,2,3,4
    """).fetchall()


def build(cache, month, download):
    root = cache / "kp"

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        return path

    listing = fetch(f"{ROOT}/{month}_List.txt").read_text().splitlines()
    listed = {ROOT + line.split()[0] for line in listing if line.strip()}
    summaries = defaultdict(list)
    groups = defaultdict(dict)
    for region, states in REGIONS.items():
        (url,) = [
            u
            for u in listed
            if f"/{region.lower()}/{month}-" in u
            and u.endswith(f"_KFHP-{region}_index.json")
        ]
        index = json.loads(fetch(url).read_bytes())
        individual = {}
        for entry in index["reporting_structure"]:
            plans = {
                p["plan_id"]
                for p in entry["reporting_plans"]
                if p["plan_market_type"] == "individual"
                and p["plan_id_type"].lower() == "hios"
            }
            if not plans:
                continue
            (file,) = entry["in_network_files"]
            individual.setdefault(file["location"], set()).update(plans)
        ((source, ids),) = individual.items()
        assert source in listed and re.fullmatch(
            re.escape(ROOT) + r"/[a-z]{2}/[a-zA-Z0-9_.-]+\.zip", source
        )
        archive = fetch(source)
        folder = root / region
        stats = ingest(archive, folder)
        assert stats["provider_rows"] and stats["rate_rows"]
        for state in sorted(states):
            local = defaultdict(lambda: defaultdict(list))
            for fips, name, city, z, code, amount in prices(
                folder, cache / "npi.parquet", state
            ):
                if state == "CA":
                    if fips == "06107":
                        if z not in TULARE[region]:
                            continue
                    elif (fips in SOUTH) != (region == "SC"):
                        continue
                local[fips][code].append([name, city, z, amount])
            directory = json.loads((US / "data" / f"{state}.json").read_bytes())
            count = 0
            for fips, (_, _, key) in directory.items():
                if not local[fips]:
                    continue
                files = [
                    US / "data" / state / f"{key}.json",
                    US / "data" / f"{state}27" / f"{fips}.json",
                ]
                matched = sorted(
                    ids
                    & {
                        p["id"]
                        for file in files
                        if file.exists()
                        for p in json.loads(file.read_bytes())["plans"]
                    }
                )
                if not matched:
                    continue
                record = {
                    "plans": matched,
                    "region": region,
                    "date": stats["last_updated_on"],
                    "source": source,
                    "index": url,
                    "prices": summarize(local[fips]),
                }
                if fips == "06107":
                    record["zips"] = TULARE[region]
                summaries[fips].append(record)
                groups[fips][region] = billing_groups(local[fips])
                count += 1
            print(region, state, count, flush=True)
    assert summaries
    out = US / "prices/kaiser"
    for fips, records in summaries.items():
        save(out / f"{fips}.json", records)
        save(out / "groups" / f"{fips}.json", groups[fips])
    path = US / "prices/index.json"
    catalog = json.loads(path.read_bytes())
    catalog["kaiser"] = sorted(summaries)
    save(path, catalog)
    for old in out.glob("[0-9]????.json"):
        if old.stem not in summaries:
            old.unlink()
            (out / "groups" / old.name).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--month", default=datetime.date.today().strftime("%Y-%m"))
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    build(args.cache, args.month, args.download)

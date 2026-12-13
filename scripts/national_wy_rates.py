"""Read BlueSelect's multipart professional schedules by product ID."""

import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

BASE = "https://mrfdata.hmhs.com/files/460/wy/inbound/local/"
ISSUER = "Blue Cross Blue Shield of Wyoming"


def parts(index):
    if index["reporting_entity_name"] != ISSUER:
        raise ValueError("Unexpected Wyoming entity")
    urls = set()
    ids = set()
    for r in index["reporting_structure"]:
        products = {
            p["plan_id"]
            for p in r["reporting_plans"]
            if p["plan_market_type"] == "individual"
            and p["issuer_name"] == ISSUER
            and p["plan_id_type"] == "hios"
            and re.fullmatch(r"11269WY\d{3}", p["plan_id"])
        }
        if not products:
            continue
        files = {
            x["location"]
            for x in r.get("in_network_files", [])
            if x["location"].startswith(BASE) and "_000005303_" in x["location"]
        }
        if not files:
            continue
        if urls and files != urls:
            raise ValueError("Different BlueSelect parts across products")
        urls = files
        ids.update(products)
    prefix = BASE + index["last_updated_on"] + "_000005303_in-network-rates_"
    n = len(urls)
    if not n or urls != {f"{prefix}{i:02}_of_{n:02}.json.gz" for i in range(1, n + 1)}:
        raise ValueError("Missing BlueSelect parts")
    return sorted(urls), ids


def merge(folder):
    # Each file restarts rate_group_id. Scope both join keys to the same
    # part to prevent cross-file joins, including reused provider IDs.
    for table, keys in (
        ("rates", ["rate_group_id"]),
        ("providers", ["provider_group_id"]),
        ("rate_providers", ["rate_group_id", "provider_group_id"]),
    ):
        replacements = ",".join(
            f"parse_path(filename)[-2] || ':' || {k} as {k}" for k in keys
        )
        duckdb.execute(
            f"""COPY (SELECT * EXCLUDE(filename) REPLACE({replacements})
            FROM read_parquet(?,filename=true)
        ) TO ? (FORMAT PARQUET)""",
            [str(folder / "*" / f"{table}.parquet"), str(folder / f"{table}.parquet")],
        )


def wyoming(cache, download, site, month=None):
    root = cache / "hmhs"
    root.mkdir(exist_ok=True, parents=True)
    month = month or date.today().replace(day=1).isoformat()
    url = BASE + month + "_Blue_Cross_Blue_Shield_of_Wyoming_index.json"

    def fetch(link):
        path = root / link.split("/")[-1]
        if download:
            download_mrf(link, path)
        return path

    files, products = parts(json.loads(fetch(url).read_bytes()))
    dates = set()
    with TemporaryDirectory(dir=root) as work:
        folder = Path(work)
        for i, source in enumerate(files):
            meta = run_rust_ingest(fetch(source), folder / str(i), codes=list(CODES))
            if meta["reporting_entity_name"] not in {
                ISSUER,
                "Blue Cross and Blue Shield of Wyoming",
            }:
                raise ValueError(source)
            dates.add(meta["last_updated_on"])
        (updated,) = dates
        merge(folder)
        for county, summary, groups in records(
            folder, cache, "WY", products, site, product=True
        ):
            summary.update(
                schedule="WYBS",
                carrier="Blue Cross Blue Shield of Wyoming BlueSelect",
                date=updated,
                index=url,
                parts=len(files),
            )
            yield county, summary, groups

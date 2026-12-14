"""Excellus individual exchange EPO professional prices for New York."""

import gzip
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duckdb
from national_hmhs import merge
from national_moda import linked_clinicians, records
from national_rates import CODES
from national_sparq_rates import fetch, individual, publication

from benefitpredict.warehouse import run_rust_ingest

BASE = "https://mrf.healthsparq.com/exc-egress.nophi.kyruushsq.com/prd/mrf/EXC_I/EXC/"
ENTITY = "Excellus BlueCross BlueShield"
HEADER = "Excellus Exchange Network"
NETWORK = "Excellus BCBS EPO"


def index_url(meta, month):
    sources = {
        (day, BASE + path)
        for p, day, path in individual(meta, month, ENTITY, "TABLE_OF_CONTENTS")
        if p["planId"].startswith("78124NY")
    }
    if len(sources) != 1:
        raise ValueError("Check Excellus individual index")
    day, url = sources.pop()
    if (
        url
        != BASE
        + f"{day}/tableOfContents/{day}_Excellus-BlueCross-BlueShield_index.json.gz"
    ):
        raise ValueError("Unexpected Excellus URL")
    return day, url


def schedules(index, day):
    if index["last_updated_on"] != day or index["reporting_entity_name"] != ENTITY:
        raise ValueError("Review Excellus publication")
    result = {}
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if (
                p["plan_market_type"] != "individual"
                or p["plan_id_type"] != "hios"
                or p["issuer_name"] != ENTITY
                or not re.fullmatch(r"78124NY(088|089|090|091)", p["plan_id"])
            ):
                continue
            # Exclude the tiered Bassett and Univera Local products.
            key = p["plan_id"], p["plan_name"]
            urls = set()
            for link in row["in_network_files"]:
                url = link["location"]
                if link["description"] != "Excellus EPO" or not re.fullmatch(
                    re.escape(BASE + day + "/inNetworkRates/")
                    + r"[GS]-[A-Za-z0-9]+-innetwork-\d+_EXC_IND_[NS]\.json\.zip",
                    url,
                ):
                    raise ValueError("Unexpected Excellus archive for " + str(key))
                urls.add(url)
            if not urls or result.setdefault(key, frozenset(urls)) != urls:
                raise ValueError("Missing or ambiguous EPO schedule")
    if not result:
        raise ValueError("No Excellus EPO files")
    return result


def eligible(site, links):
    plans = defaultdict(lambda: defaultdict(set))
    for county, (_, _, key) in json.loads((site / "data/NY.json").read_bytes()).items():
        old = json.loads((site / "data/NY" / f"{key}.json").read_bytes())["plans"]
        prior = {
            p["id"]: p["name"].split(",")[0]
            for p in old
            if p["issuer"] == "Excellus Health Plan, Inc"
            and p["network"] == NETWORK
            and p["type"] == "EPO"
        }
        for p in json.loads((site / "data/NY27" / f"{county}.json").read_bytes())[
            "plans"
        ]:
            pid = p["id"]
            if pid not in prior or p["issuer"] != "Excellus" or p["type"] != "EPO":
                continue
            name = prior[pid]
            if name == "Base Catastrophic":
                name = "Catastrophic"
            if p["name"].split(" · ")[1:2] != [name]:
                continue
            urls = links.get((pid[:10], "Base" if name == "Catastrophic" else name))
            if urls:
                plans[urls][county].add(pid)
    return plans


def combine(parts, folder, cache):
    # Keep both IDs scoped to the source file. One office rate can be
    # repeated for thousands of provider references within that file.
    for i, part in enumerate(parts):
        target = folder / str(i)
        target.mkdir()
        for name in ("rates", "providers", "rate_providers"):
            os.link(part / (name + ".parquet"), target / (name + ".parquet"))
    merge(folder)

    with duckdb.connect(config={"threads": 2, "memory_limit": "2GB"}) as db:
        linked_clinicians(db, folder, cache, "mvp-clinicians.parquet")
        db.execute(
            """CREATE TABLE office AS SELECT DISTINCT provider_group_id,
            billing_code,billing_code_type,billing_class,lower(negotiated_type) AS negotiated_type,
            negotiated_rate,modifiers,service_codes
            FROM read_parquet(?) r JOIN read_parquet(?) g USING(rate_group_id)
            SEMI JOIN read_parquet(?) p USING(provider_group_id)
            WHERE r.billing_class='professional' AND lower(negotiated_type) IN ('fee schedule','negotiated')
            AND negotiated_rate > 0""",
            [
                str(folder / f"{t}.parquet")
                for t in ("rates", "rate_providers", "providers")
            ],
        )
        db.execute(
            """CREATE TABLE numbered AS SELECT row_number() OVER() AS rate_group_id,* FROM office"""
        )
        db.execute(
            "COPY (SELECT * EXCLUDE(provider_group_id) FROM numbered) TO ? (FORMAT PARQUET)",
            [str(folder / "rates.parquet")],
        )
        db.execute(
            "COPY (SELECT rate_group_id,provider_group_id FROM numbered) TO ? (FORMAT PARQUET)",
            [str(folder / "rate_providers.parquet")],
        )


def exc_rates(cache, download, site, month):
    root = cache / "excellus"
    root.mkdir(parents=True, exist_ok=True)
    day, index = index_url(
        json.loads(
            fetch(root, BASE + "latest_metadata.json", download, True).read_bytes()
        ),
        month,
    )
    with gzip.open(fetch(root, index, download, True)) as stream:
        linked = schedules(json.load(stream), day)
    by_files = eligible(site, linked)
    if not by_files:
        raise ValueError("No Excellus plans in both catalogs")
    with TemporaryDirectory(dir=root) as tmp:
        raw = Path(tmp)
        active = {}
        for i, url in enumerate(sorted(set.union(*(set(urls) for urls in by_files)))):
            # Archive names repeat across monthly publication directories.
            source = fetch(root, url, download, force=True)
            with ZipFile(source) as archive:
                if archive.namelist() != [source.stem]:
                    raise ValueError("Unexpected archive " + url)
            part = raw / str(i)
            stats = run_rust_ingest(
                source,
                part,
                codes=list(CODES),
                outpatient_only=True,
                expected_network=HEADER,
                filter_network=True,
            )
            # Both operating divisions publish parts of the same index.
            if stats["reporting_entity_name"] not in (ENTITY, "Univera Healthcare"):
                raise ValueError("Check Excellus reporting entity")
            publication(stats["last_updated_on"], day)
            if stats["provider_rows"] and stats["rate_rows"]:
                active[url] = part, stats["last_updated_on"]
        merged = {}
        for urls, counties in by_files.items():
            ids = set.union(*counties.values())
            parts = [active[url] for url in sorted(urls) if url in active]
            if not parts:
                raise ValueError("No exchange provider references")
            dates = sorted({date for _, date in parts})
            with TemporaryDirectory(dir=root) as work:
                folder = Path(work)
                combine([p for p, _ in parts], folder, cache)
                for county, summary, groups in records(
                    folder,
                    cache,
                    "NY",
                    ids,
                    site,
                    supplement=True,
                    unique_only=True,
                    fee_fallback=True,
                    urgent=True,
                ):
                    matched = sorted(
                        counties.get(county, set()) & set(summary["plans"])
                    )
                    if not matched or not summary["related"]:
                        continue
                    key = (
                        county,
                        json.dumps(
                            [dates, summary["prices"], summary.get("feeCodes"), groups],
                            sort_keys=True,
                        ),
                    )
                    if key in merged:
                        merged[key][1]["plans"].extend(matched)
                        continue
                    summary.update(
                        schedule="EXC" + matched[0][:10],
                        plans=matched,
                        date=dates[0],
                        carrier="Excellus · Exchange EPO",
                        organizationNpi=True,
                        individualNpi=True,
                        issuerNetwork=True,
                        networkName=HEADER,
                        index=index,
                    )
                    merged[key] = county, summary, groups
        if not merged:
            raise ValueError("No matching Excellus organization prices")
        print("Excellus", len(merged), "county schedules", flush=True)
        yield from merged.values()

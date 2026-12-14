"""Blue Cross NC individual HIOS plans linked to named provider networks."""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

PAGE = "https://www.bcbsnc.com/policies-best-practices/machine-readable-files"
ROOT = "https://mrfmftprod.bcbsnc.com/prod/etl/outbound/"
INDEX = ROOT + "table-of-contents/non-aso/"
ISSUER = "Blue Cross and Blue Shield of North Carolina"

# Exact file family, network on provider references, network in the plan catalog.
NETWORKS = {
    "11512NC044": (
        "Blue-Home-Cone-Health_B00000000026",
        "Blue Home Cone Health",
        "EPO Blue Home Cone",
    ),
    "11512NC039": (
        "Blue-Home-UNC_B00000000006",
        "Blue Home UNC Health Alliance",
        "EPO Blue Home UNCHA",
    ),
    "11512NC040": (
        "Blue-Home-Novant_B00000000014",
        "Blue Home Novant",
        "EPO Blue Home Novant",
    ),
    "11512NC006": (
        "Preferred-Provider-Network_B00000000001",
        "Preferred Provider Network (PPN)",
        "PPO Blue Advantage/Options",
    ),
    "11512NC010": (
        "Blue-Value-Network_B00000000003",
        "Blue Value (LCST)",
        "POS Blue Value",
    ),
}


def schedules(index):
    if index["reporting_entity_name"] != ISSUER.lower():
        raise ValueError("Unexpected NC issuer")
    plans = defaultdict(set)
    urls = defaultdict(set)
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            pid = p["plan_id"]
            product = pid[:10]
            if (
                p["issuer_name"] != ISSUER.lower()
                or p["plan_market_type"] != "individual"
                or p["plan_id_type"] != "hios"
                or not re.fullmatch(r"11512NC\d{7}", pid)
                or product not in NETWORKS
            ):
                continue
            family = NETWORKS[product][0]
            for entry in row["in_network_files"]:
                url = entry["location"]
                if not re.fullmatch(
                    re.escape(ROOT + "in-network-rates/")
                    + r"\d{4}-\d\d-\d\d_"
                    + re.escape(family)
                    + r"_in-network-rates\.json\.gz",
                    url,
                ):
                    raise ValueError("Unexpected network for " + pid)
                plans[product].add(pid)
                urls[product].add(url)
    for product in NETWORKS:
        if len(urls[product]) != 1:
            raise ValueError("Missing or ambiguous file for " + product)
        yield product, next(iter(urls[product])), plans[product]


def ingest(path, folder, header):
    meta = run_rust_ingest(path, folder, codes=list(CODES), expected_network=header)
    if meta["reporting_entity_name"] != ISSUER:
        raise ValueError("Unexpected NC rate file")
    return meta["last_updated_on"]


def add_clinicians(folder, cache):
    # A registry name is only safe on an individually identified provider
    # reference. Never label an employer or multi-NPI group as one physician.
    target = folder / "providers.parquet"
    temp = folder / "identified.parquet"
    duckdb.execute(
        """
        COPY (WITH providers AS (SELECT * FROM read_parquet(?)),
        singles AS (SELECT provider_group_id FROM providers GROUP BY 1 HAVING count(*)=1)
        SELECT p.* REPLACE(CASE WHEN s.provider_group_id IS NOT NULL AND p.tin=p.npi
            AND p.business_name='' AND n.display IS NOT NULL
            THEN n.display || ' · NPI ' || p.npi ELSE p.business_name END AS business_name)
        FROM providers p LEFT JOIN singles s USING(provider_group_id)
        LEFT JOIN read_parquet(?) n USING(npi)) TO ? (FORMAT PARQUET)
    """,
        [str(target), str(cache / "nc-clinicians.parquet"), str(temp)],
    )
    temp.replace(target)


def nc_rates(cache, download, site, month):
    root = cache / "nc"
    root.mkdir(exist_ok=True, parents=True)
    page = root / "landing"
    if download:
        download_mrf(PAGE, page, force=True)
    index_url = max(
        re.findall(
            re.escape(INDEX)
            + r"\d{4}-\d\d-\d\d_blue-cross-and-blue-shield-of-north-carolina_index\.json",
            page.read_text(),
        )
    )

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        return path

    index = json.loads(fetch(index_url).read_bytes())
    day = date.fromisoformat(index["last_updated_on"])
    if not -31 <= (date.fromisoformat(month) - day).days <= 62:
        raise ValueError("Review BCBS NC index date")
    for product, url, ids in schedules(index):
        _, header, network = NETWORKS[product]
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            updated = ingest(fetch(url), folder, header)
            if abs((day - date.fromisoformat(updated)).days) > 31:
                raise ValueError("Review NC file date")
            add_clinicians(folder, cache)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                "NC",
                ids,
                site,
                required_network=network,
                universal=True,
                urgent=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="BCBSNC" + product[-3:],
                    index=index_url,
                    source=url,
                    date=updated,
                    networkName=header,
                    individualNpi=True,
                    carrier="Blue Cross NC · " + network,
                )
                yield county, summary, groups
                count += 1
            print(product, header, count, flush=True)
            if not count:
                raise ValueError("No matching local prices for " + product)

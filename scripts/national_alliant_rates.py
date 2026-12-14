"""Alliant exchange contracts in Georgia and Tennessee, by base HIOS plan ID."""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

BASE = "https://alliantplans.com/json/pt/"
DIRECTORY = BASE + "latestpt_nlc.html"
ISSUER = "Alliant Health Plans, Inc."
# Catalog network, provider-reference label, individual products in this series.
NETWORKS = {
    "hoa": (
        "Alliant Health Plans",
        "Alliant Health Plans",
        {"83761GA004", "83761GA011", "29854TN001"},
    ),
    "care": ("Vitruvian Health Plus Care", "Vitruvian Plus Care", {"83761GA013"}),
}


def schedules(index):
    if index["reporting_entity_name"] != ISSUER:
        raise ValueError("Review Alliant index issuer")
    mapped = defaultdict(set)
    for row in index["reporting_structure"]:
        ids = set()
        for p in row["reporting_plans"]:
            if p["plan_market_type"] != "individual" or p["plan_id_type"] != "hios":
                continue
            # The statewide index includes each cost-sharing variant. Only
            # accept base on-exchange listings, never off-exchange 00 alone.
            if re.fullmatch(r"(?:83761GA|29854TN)\d{7}01", p["plan_id"]):
                ids.add(p["plan_id"][:14])
        if not ids:
            continue
        for f in row["in_network_files"]:
            link = f["location"]
            match = re.fullmatch(
                re.escape(BASE)
                + r"(\d{4}-\d\d-\d\d)_alliant-health-plans_in-network-rates-individual_(\w+)\.json",
                link,
            )
            if not match:
                raise ValueError("Unexpected Alliant file")
            tag = match[2]
            if tag not in NETWORKS:
                continue
            if not all(pid[:10] in NETWORKS[tag][2] for pid in ids):
                raise ValueError("Unexpected Alliant product")
            mapped[tag, link].update(ids)
    if sorted(tag for tag, _ in mapped) != sorted(NETWORKS):
        raise ValueError("Missing or ambiguous Alliant medical file")
    return mapped


def alliant_rates(cache, download, site, month):
    root = cache / "alliant"
    root.mkdir(exist_ok=True, parents=True)
    page = root / "listing"
    if download:
        download_mrf(DIRECTORY, page, force=True)
    (url,) = set(
        re.findall(
            re.escape(BASE) + r"\d{4}-\d\d-\d\d_alliant-health-plans_index_nlc\.json",
            page.read_text(),
        )
    )
    if download:
        download_mrf(url, root / "index", force=True)
    index = json.loads((root / "index").read_bytes())
    day = date.fromisoformat(index["last_updated_on"])
    if (
        day.isoformat() not in url
        or not -31 <= (date.fromisoformat(month) - day).days <= 62
    ):
        raise ValueError("Review Alliant index date")
    for (tag, link), ids in schedules(index).items():
        network, header, _ = NETWORKS[tag]
        path = root / link.split("/")[-1]
        if download:
            download_mrf(link, path)
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            stats = run_rust_ingest(
                path,
                folder,
                codes=list(CODES),
                expected_network=header,
                outpatient_only=True,
            )
            stamp = stats["last_updated_on"]
            if (
                stats["reporting_entity_name"] != ISSUER
                or stamp not in link
                or not 0 <= (day - date.fromisoformat(stamp)).days <= 45
            ):
                raise ValueError("Review Alliant network date and issuer")
            n = 0
            for state in sorted({pid[5:7] for pid in ids}):
                for county, summary, groups in records(
                    folder,
                    cache,
                    state,
                    ids,
                    site,
                    supplement=state == "GA",
                    required_network=network,
                    unspecified_place=True,
                ):
                    if not summary["related"]:
                        continue
                    summary.update(
                        schedule="ALLIANT" + state + tag.upper(),
                        date=stamp,
                        networkName=header,
                        carrier="Alliant · "
                        + network
                        + " · Professional rate, site unspecified",
                        unspecifiedPlace=True,
                        index=url,
                        source=link,
                    )
                    yield county, summary, groups
                    n += 1
            print(tag, n, flush=True)
            if not n:
                raise ValueError("No matches for Alliant " + tag)

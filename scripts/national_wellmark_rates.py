"""Individual Wellmark professional schedules for Iowa and South Dakota."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from national_moda import linked_organizations, records
from national_rates import CODES
from national_sparq_rates import fetch, individual

from benefitpredict.warehouse import run_rust_ingest

BASE = "https://mrf.healthsparq.com/wmrk-egress.nophi.kyruushsq.com/prd/mrf/WMRK_I/WELLMARK/"


class Network(NamedTuple):
    product: str
    issuer: str
    kind: str
    catalog: str
    header: str
    archive: str
    label: str


IA = "Wellmark Health Plan of Iowa, Inc."
NETWORKS = {
    "WMKIA": Network(
        "25896IA037",
        IA,
        "HMO",
        "Wellmark Health Plan of Iowa",
        "HMO Wellmark Health Plan of Iowa",
        "1_13A0",
        "Iowa HMO",
    ),
    # Keep the source spelling in both the marketplace and rate files.
    "WMKUPH": Network(
        "25896IA037",
        IA,
        "HMO",
        "Welmark Health Plan of Iowa - UPH",
        "Wellmark Blue HMO I UnityPoint Health",
        "9_13A0",
        "UnityPoint Health",
    ),
    "WMKSD": Network(
        "50305SD031",
        "Wellmark of South Dakota, Inc.",
        "EPO",
        "Wellmark Blue EPO- South Dakota",
        "Wellmark Blue EPO",
        "11_57A0",
        "South Dakota EPO",
    ),
}


def index_url(meta, month):
    links = {
        (day, path)
        for p, day, path in individual(meta, month, "Wellmark", "TABLE_OF_CONTENTS")
        if p["planId"] in {n.product for n in NETWORKS.values()}
    }
    if len(links) != 1:
        raise ValueError("Review Wellmark indexes")
    day, path = links.pop()
    if path != f"{day}/tableOfContents/{day}_WELLMARK_index.json.gz":
        raise ValueError("Unexpected Wellmark index")
    return day, BASE + path


def schedules(index, day):
    if (
        index["last_updated_on"] != day
        or index["reporting_entity_name"].upper() != "WELLMARK"
    ):
        raise ValueError("Check Wellmark issuer and date")
    expected = {
        BASE + f"{day}/inNetworkRates/{day}_WMK_I_PLAN{n.archive}_Wellmark.json.gz": tag
        for tag, n in NETWORKS.items()
    }
    result = {}
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if (
                p["plan_market_type"] != "individual"
                or p["plan_id_type"] != "hios"
                or p["issuer_name"] != "WELLMARK"
                or p["plan_id"] not in {n.product for n in NETWORKS.values()}
            ):
                continue
            for link in row["in_network_files"]:
                url = link["location"]
                tag = expected.get(url)
                if not tag or NETWORKS[tag].product != p["plan_id"]:
                    raise ValueError("Review Wellmark archive for " + p["plan_id"])
                result[tag] = url
    if result.keys() != NETWORKS.keys():
        raise ValueError("Missing Wellmark individual network")
    return result


def eligible(plan, n):
    return (
        plan["id"][:10] == n.product
        and plan["issuer"] == n.issuer
        and plan["type"] == n.kind
        and plan["network"] == n.catalog
        and ("UnityPoint" in plan["name"]) == ("UnityPoint" in n.header)
    )


def wellmark_rates(cache, download, site, month):
    root = cache / "wellmark"
    root.mkdir(parents=True, exist_ok=True)
    day, index = index_url(
        json.loads(
            fetch(root, BASE + "latest_metadata.json", download, True).read_bytes()
        ),
        month,
    )
    with gzip.open(fetch(root, index, download, True)) as stream:
        sources = schedules(json.load(stream), day)
    for tag, url in sorted(sources.items()):
        n = NETWORKS[tag]
        state = n.product[5:7]
        ids = {
            p["id"]
            for path in (site / "data" / state).glob("*.json")
            for p in json.loads(path.read_bytes())["plans"]
            if eligible(p, n)
        }
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            stats = run_rust_ingest(
                fetch(root, url, download),
                folder,
                codes=list(CODES),
                outpatient_only=True,
                expected_network=n.header,
                filter_network=True,
            )
            if (
                stats["reporting_entity_name"] != "Wellmark"
                or stats["last_updated_on"] != day
                or not stats["provider_rows"]
            ):
                raise ValueError("Check Wellmark network " + tag)
            # Wellmark lists billing businesses against individual clinician NPIs.
            linked_organizations(folder, cache, retain_groups=True)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                state,
                ids,
                site,
                required_network=n.catalog,
                unique_only=True,
                fee_fallback=True,
                urgent=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule=tag,
                    carrier="Wellmark · " + n.label,
                    date=day,
                    index=index,
                    source=url,
                    issuerNetwork=True,
                    networkName=n.header,
                )
                yield county, summary, groups
                count += 1
            if not count:
                raise ValueError("No Wellmark local prices for " + tag)
            print(tag, count, "county schedules", flush=True)

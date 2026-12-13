"""Match local multipart medical schedules by individual product and network."""

import gzip
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import ijson
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest


@dataclass(frozen=True)
class Network:
    state: str
    base: str
    issuer: str
    index_name: str
    code: str
    number: str
    product_pattern: str
    name: str
    header: str
    catalog: str | None = None
    highmark_issuer: str | None = None


WY = Network(
    "WY",
    "https://mrfdata.hmhs.com/files/460/wy/inbound/local/",
    "Blue Cross Blue Shield of Wyoming",
    "Blue_Cross_Blue_Shield_of_Wyoming",
    "WYBS",
    "000005303",
    r"11269WY\d{3}",
    "BlueSelect",
    "Blue Select",
)
ND = (
    "ND",
    "https://mrfdata.hmhs.com/files/320/nd/inbound/local/",
    "Blue Cross Blue Shield of North Dakota",
    "BlueCrossBlueShieldND",
)
# 5200 covers multiple products. Only use the product-specific local schedules.
NETWORKS = (
    WY,
    Network(
        "PA",
        "https://mrfdata.hmhs.com/files/378/pa/inbound/local/",
        "Highmark Blue Shield Pennsylvania",
        "Highmark_Blue_Shield_of_Pennsylvania",
        "PADS",
        "000008016",
        r"33709PA\d{3}",
        "ACA Select",
        "ACA Select",
        highmark_issuer="Highmark, Inc.",
    ),
    Network(
        "WV",
        "https://mrfdata.hmhs.com/files/443/wv/inbound/local/",
        "Highmark Blue Cross Blue Shield West Virginia",
        "Highmark_Blue_Cross_Blue_Shield_of_West_Virginia",
        "WVPP",
        "000000647",
        r"31274WV\d{3}",
        "PPO",
        "WV PPO (Non Product)",
        "Highmark WV PPO",
        "Highmark WV",
    ),
    Network(
        "DE",
        "https://mrfdata.hmhs.com/files/070/del/inbound/local/",
        "Highmark Blue Cross Blue Shield Delaware",
        "Highmark_Blue_Cross_Blue_Shield_of_Delaware",
        "DEPP",
        "000000803",
        r"76168DE\d{3}",
        "PPO",
        "DE PPO (Non Product)",
        "Highmark DE PPO",
        "Highmark DE.",
    ),
    Network(
        *ND,
        "NDPP",
        "000005202",
        "37160ND241",
        "Preferred Blue PPO",
        "Preferred Blue PPO",
        "Preferred Blue PPO-National",
    ),
    Network(
        *ND,
        "NDTR",
        "000005232",
        "37160ND248",
        "DakotaBlue Trinity",
        "DakotaBlue Trinity",
        "Tiered Network- Trinity",
    ),
    Network(
        *ND,
        "NDAL",
        "000005233",
        "37160ND248",
        "DakotaBlue Altru",
        "Dakota Blue Altru",
        "Tiered Network- Altru",
    ),
)


def parts(index, network):
    if index["reporting_entity_name"] != network.issuer:
        raise ValueError(f"Unexpected entity for {network.code}")
    urls = set()
    ids = set()
    for r in index["reporting_structure"]:
        products = {
            p["plan_id"]
            for p in r["reporting_plans"]
            if p["plan_market_type"] == "individual"
            and p["issuer_name"] == (network.highmark_issuer or network.issuer)
            and (
                not network.highmark_issuer
                or p["plan_name"].endswith(
                    ":" + network.base.split("/files/")[1][:3] + network.number
                )
            )
            and p["plan_id_type"] == "hios"
            and re.fullmatch(network.product_pattern, p["plan_id"])
            and (
                network.state != "ND"
                or p["plan_name"].endswith(":320" + network.number)
            )
            and (
                network.code not in {"NDAL", "NDTR"}
                or p["plan_name"].split(":")[0] == network.name
            )
        }
        if not products:
            continue
        files = {
            x["location"]
            for x in r.get("in_network_files", [])
            if x["location"].startswith(network.base)
            and f"_{network.number}_" in x["location"]
        }
        if not files:
            continue
        if urls and files != urls:
            raise ValueError(f"Different {network.name} parts across products")
        urls = files
        ids.update(products)
    # Highmark sometimes posts schedules dated one day before the index.
    day = date.fromisoformat(index["last_updated_on"])
    if (
        network.highmark_issuer
        and urls
        and not any(u.startswith(network.base + day.isoformat()) for u in urls)
    ):
        day -= timedelta(days=1)
    prefix = network.base + day.isoformat() + f"_{network.number}_in-network-rates_"
    n = len(urls)
    if not n or urls != {f"{prefix}{i:02}_of_{n:02}.json.gz" for i in range(1, n + 1)}:
        raise ValueError(f"Missing {network.name} parts")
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


def check_network(path, network):
    # Provider references precede the large in-network array. Check every
    # group before accepting a file, even when two networks share a product.
    found = False
    with gzip.open(path) as stream:
        for prefix, event, value in ijson.parse(stream):
            if prefix == "in_network":
                if found:
                    return
                break
            if prefix == "provider_references.item" and event == "start_map":
                names = []
            if prefix == "provider_references.item.network_name.item":
                names.append(value)
            if prefix == "provider_references.item" and event == "end_map":
                if names != [network.header]:
                    raise ValueError(f"Unexpected network {names} in {path}")
                found = True
    raise ValueError(f"Missing network information in {path}")


def regional_rates(cache, download, site, network, month=None):
    root = cache / "hmhs"
    root.mkdir(exist_ok=True, parents=True)
    month = month or date.today().replace(day=1).isoformat()
    url = network.base + month + "_" + network.index_name + "_index.json"

    def fetch(link):
        path = root / link.split("/")[-1]
        if download:
            download_mrf(link, path)
        return path

    files, products = parts(json.loads(fetch(url).read_bytes()), network)
    dates = set()
    with TemporaryDirectory(dir=root) as work:
        folder = Path(work)
        for i, source in enumerate(files):
            path = fetch(source)
            check_network(path, network)
            meta = run_rust_ingest(path, folder / str(i), codes=list(CODES))
            allowed = {network.highmark_issuer or network.issuer}
            if network.state == "WY":
                allowed.add("Blue Cross and Blue Shield of Wyoming")
            if meta["reporting_entity_name"] not in allowed:
                raise ValueError(source)
            dates.add(date.fromisoformat(meta["last_updated_on"]))
        # The institutional file can be published a day before professional rates.
        updated = min(dates).isoformat()
        if len(dates) > 1:
            updated += " to " + max(dates).isoformat()
        merge(folder)
        for county, summary, groups in records(
            folder,
            cache,
            network.state,
            products,
            site,
            product=True,
            supplement=network.state == "PA",
            required_name="my Direct Blue " if network.code == "PADS" else None,
            required_network=network.catalog,
            specialist_af=network.state == "ND",
            derived=bool(network.highmark_issuer),
        ):
            summary.update(
                schedule=network.code,
                carrier=network.issuer + " " + network.name,
                date=updated,
                index=url,
                parts=len(files),
            )
            if network.highmark_issuer:
                summary.update(
                    derived=True,
                    carrier=(network.catalog or "Highmark PA ACA Select")
                    + " · Derived estimate",
                )
            yield county, summary, groups

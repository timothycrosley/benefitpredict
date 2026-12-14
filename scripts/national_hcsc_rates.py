"""HCSC individual medical rates. Exclude capitation and national rental files."""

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

# Provider network header -> catalog network. Never infer from the issuer alone.
MARKETS = {
    "MT": (
        "Montana",
        {
            "Blue Focus POS": "Blue Focus POS",
            "Blue Preferred PPO": "Blue Preferred PPO",
        },
    ),
    "NM": ("New Mexico", {"Blue Community HMO Network": "Blue Community HMO"}),
    "OK": (
        "Oklahoma",
        {"MyBlue HMO": "MyBlue HMO", "Blue Advantage PPO": "Blue Advantage PPO"},
    ),
    "IL": (
        "Illinois",
        {
            "Blue Precision HMO": "Blue Precision HMO",
            "BlueCare Direct in collaboration with Advocate Health Care": "BlueCare Direct HMO",
            "MyBlue Plus": "MyBlue Plus ",
            "Blue Choice Preferred PPO": "Blue Choice Preferred PPO",
        },
    ),
    "TX": (
        "Texas",
        {"MyBlue Health HMO": "MyBlueHealth", "Blue Advantage HMO": "Blue Advantage"},
    ),
}
ROOT = "https://app0004702110a5prdnc868.blob.core.windows.net/toc/"


def medical_files(index, state):
    name, labels = MARKETS[state]
    issuer = "Blue Cross and Blue Shield of " + name
    if index["reporting_entity_name"] != issuer:
        raise ValueError(issuer)
    found = defaultdict(set)
    sources = {}
    for item in index["reporting_structure"]:
        products = {
            p["plan_id"]
            for p in item["reporting_plans"]
            if p["plan_market_type"] == "individual"
            and p["plan_id_type"].lower() == "hios"
            and p["issuer_name"] == issuer
            and re.fullmatch(r"\d{5}" + state + r"\d{3}", p["plan_id"])
        }
        if not products:
            continue
        for entry in item.get("in_network_files", []):
            header = entry["description"].removesuffix(" in-network file")
            if header not in labels:
                continue
            url = entry["location"]
            suffix = (issuer + "_" + header).replace(" ", "-")
            if not re.fullmatch(
                r"https://app0004702110a5prdnc\d{3}\.blob\.core\.windows\.net/output/\d{4}-\d\d-\d\d_"
                + re.escape(suffix)
                + r"_in-network-rates\.json\.gz",
                url,
            ):
                raise ValueError(url)
            if sources.setdefault(header, url) != url:
                raise ValueError("Multiple medical files for " + header)
            found[header].update(products)
    if found.keys() != labels.keys():
        raise ValueError(f"Review {state} networks {labels.keys() - found.keys()}")
    return [
        (header, labels[header], found[header], sources[header]) for header in labels
    ]


def hcsc_rates(cache, download, site, month):
    root = cache / "hcsc-rates"
    root.mkdir(parents=True, exist_ok=True)

    def fetch(url, refresh=False):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path, force=refresh)
        return path

    for state, (name, _) in MARKETS.items():
        page_url = f"https://www.bcbs{state.lower()}.com/member/machine-readable-files"
        page = root / (state + ".html")
        if download:
            download_mrf(page_url, page, force=True)
        suffix = (
            "_Blue-Cross-and-Blue-Shield-of-" + name.replace(" ", "-") + "_index.json"
        )
        index_url = max(
            re.findall(
                re.escape(ROOT) + r"\d{4}-\d\d-\d\d" + re.escape(suffix),
                page.read_text(),
            )
        )
        index = json.loads(fetch(index_url).read_bytes())
        day = date.fromisoformat(index["last_updated_on"])
        if not -31 <= (date.fromisoformat(month) - day).days <= 62:
            raise ValueError(f"Review {state} index date {day}")
        for header, network, ids, url in medical_files(index, state):
            path = fetch(url)
            with TemporaryDirectory(dir=root) as work:
                folder = Path(work)
                meta = run_rust_ingest(
                    path, folder, codes=list(CODES), expected_network=header
                )
                updated = date.fromisoformat(meta["last_updated_on"])
                if (
                    meta["reporting_entity_name"] != index["reporting_entity_name"]
                    or abs((updated - day).days) > 31
                ):
                    raise ValueError(url)
                # Most groups occur only on unrelated services. Reduce the joins
                # before looking up specialty, registry address and phone.
                duckdb.execute(
                    """COPY (SELECT DISTINCT p.* FROM read_parquet(?) AS p JOIN
                    (SELECT DISTINCT provider_group_id FROM read_parquet(?)) AS ids USING (provider_group_id)) TO ? (FORMAT PARQUET)""",
                    [
                        str(folder / "providers.parquet"),
                        str(folder / "rate_providers.parquet"),
                        str(folder / "linked.parquet"),
                    ],
                )
                (folder / "linked.parquet").replace(folder / "providers.parquet")
                code = "HCSC" + state + re.sub("[^a-zA-Z]", "", network)
                n = 0
                for county, summary, groups in records(
                    folder,
                    cache,
                    state,
                    ids,
                    site,
                    product=True,
                    required_network=network,
                    urgent=True,
                    supplement=(site / "data" / (state + "27")).is_dir(),
                ):
                    if not summary["related"]:
                        continue
                    summary.update(
                        schedule=code,
                        index=index_url,
                        source=url,
                        date=updated.isoformat(),
                        networkName=header,
                        carrier=f"BCBS {state} · {network.strip()}",
                    )
                    yield county, summary, groups
                    n += 1
                print(state, header, n, flush=True)
                if not n:
                    raise ValueError("No matched groups for " + header)

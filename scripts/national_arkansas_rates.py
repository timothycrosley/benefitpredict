"""True Blue PPO exchange products. Never import the out-of-state BlueCard links."""

import gzip
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_hmhs import merge
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

INDEX = "https://mrf.arkansasbluecross.com/mrf/"
ROOT = "https://mrf-files.arkansasbluecross.com/machine-readable-files/Public/"
NETWORK = "True Blue PPO"
PRODUCTS = {
    "75293AR120": (
        "us_abcbs",
        "ABCBS",
        "USAble Mutual Insurance Company d/b/a Arkansas Blue Cross and Blue Shield",
        "usable_mutual_insurance_company_dba_arkansas_blue_cross_and_blue_shield",
        "Arkansas Blue Cross and Blue Shield",
    ),
    "13262AR023": (
        "hmo_ha",
        "HTADV",
        "HMO Partners, Inc. d/b/a/ Health Advantage",
        "hmo_partners_inc_dba_healthadvantage",
        "Health Advantage",
    ),
    "48772AR001": (
        "hmo_octave",
        "OCTAVE",
        "USAble HMO Inc. d/b/a/ OCTAVE",
        "usable_hmo_inc_dba_octave",
        "Octave",
    ),
}


def files(index, month, product):
    _, prefix, entity, slug, _ = PRODUCTS[product]
    if index["reporting_entity_name"] != entity or index["last_updated_on"] != month:
        raise ValueError("Arkansas index date or issuer changed")
    candidates = [
        row
        for row in index["reporting_structure"]
        if any(
            p["plan_id"] == product
            and p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "hios"
            and p["plan_name"] == prefix + " IND ON-EXCH " + entity
            for p in row["reporting_plans"]
        )
    ]
    if len(candidates) != 1:
        raise ValueError("Missing or ambiguous Arkansas exchange product")
    parts = {}
    for f in candidates[0]["in_network_files"]:
        url = f["location"]
        if not url.startswith(ROOT):
            continue
        hit = re.fullmatch(
            re.escape(ROOT)
            + r"(\d{4}-\d\d-\d\d)_"
            + slug
            + r"_true_blue_ppo_individual_metallic_in-network-rates_(\d+)_of_(\d+)\.json\.gz",
            url,
        )
        if not hit or int(hit[2]) in parts:
            raise ValueError("Unexpected Arkansas local file")
        day, num, count = hit.groups()
        parts[int(num)] = (day, int(count), url)
    if (
        not parts
        or sorted(parts) != list(range(1, len(parts) + 1))
        or len({d for d, _, _ in parts.values()}) != 1
        or any(n != len(parts) for _, n, _ in parts.values())
    ):
        raise ValueError("Missing Arkansas file part")
    day = parts[1][0]
    if not 0 <= (date.fromisoformat(month) - date.fromisoformat(day)).days <= 62:
        raise ValueError("Stale Arkansas files")
    return day, [parts[k][2] for k in sorted(parts)]


def arkansas_rates(cache, download, site, month):
    root = cache / "arkansas"
    root.mkdir(exist_ok=True, parents=True)
    for product, (key, prefix, entity, _, name) in PRODUCTS.items():
        url = INDEX + key + "_hii_arkbluecross_index"
        path = root / (key + ".index")
        if download:
            download_mrf(url, path, force=True)
        with gzip.open(path) as stream:
            day, links = files(json.load(stream), month, product)
        with TemporaryDirectory(dir=root) as temp:
            folder = Path(temp)
            for i, link in enumerate(links):
                part = folder / str(i)
                source = root / link.split("/")[-1]
                if download:
                    download_mrf(link, source)
                stats = run_rust_ingest(
                    source,
                    part,
                    codes=list(CODES),
                    expected_network=NETWORK.upper(),
                    outpatient_only=True,
                )
                if (
                    stats["reporting_entity_name"] != entity
                    or stats["last_updated_on"] != day
                    or not stats["provider_rows"]
                ):
                    raise ValueError(link)
            merge(folder)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                "AR",
                {product},
                site,
                product=True,
                required_network=NETWORK,
                fee_schedule=True,
                urgent=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="ARBLUE" + prefix,
                    carrier=name + " · Fee schedule",
                    date=day,
                    networkName=NETWORK.upper(),
                    index=url,
                    parts=len(links),
                    feeSchedule=True,
                )
                yield county, summary, groups
                count += 1
            print(prefix, count, flush=True)
            if not count:
                raise ValueError("No matched prices for " + product)

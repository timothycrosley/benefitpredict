"""Tennessee individual exchange medical contracts. Network E and S share an ID."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_hmhs import merge
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://d7k0rj9u1dp84.cloudfront.net/"
DIRECTORY = ROOT + "non_aso_directory.json"
ISSUER = "BCBS TENNESSEE, INC."
PRODUCT = "14002TN040"
NETWORKS = {"E": "58M0", "S": "58A0"}


def links(index, letter):
    if index["reporting_entity_name"] != ISSUER:
        raise ValueError("Unexpected Tennessee index")
    day = date.fromisoformat(index["last_updated_on"]).isoformat()
    prefix = (
        ROOT
        + f"TCR_Output_JSON/B{letter}01/{day}_890_{NETWORKS[letter]}_in-network-rates_"
    )
    parts = set()
    for row in index["reporting_structure"]:
        if not any(
            p["plan_market_type"] == "individual"
            and p["plan_id_type"] == "HIOS"
            and p["plan_id"] == PRODUCT
            and p.get("issuer_name") == ISSUER
            for p in row["reporting_plans"]
        ):
            continue
        for entry in row["in_network_files"]:
            if entry["description"] != f"In-Network File Network {letter} - Home":
                continue
            match = re.fullmatch(
                re.escape(prefix) + r"(\d{4})_of_(\d+)\.json\.gz", entry["location"]
            )
            if not match:
                raise ValueError("Unexpected Tennessee file")
            parts.add((int(match[1]), int(match[2]), entry["location"]))
    if (
        not parts
        or len(parts) > 150
        or [(n, total) for n, total, _ in sorted(parts)]
        != [(i + 1, len(parts)) for i in range(len(parts))]
    ):
        raise ValueError("Incomplete Tennessee network " + letter)
    return [url for _, _, url in sorted(parts)]


def tennessee_rates(cache, download, site, month):
    root = cache / "tn"
    root.mkdir(exist_ok=True, parents=True)
    if download:
        download_mrf(DIRECTORY, root / "toc", force=True)
    (url,) = json.loads((root / "toc").read_bytes())["TOC_Files"]
    if not re.fullmatch(
        re.escape(ROOT) + r"TCR_TOC_Output/NON-ASO/\d{4}-\d\d-\d\d_bcbst_index.json",
        url,
    ):
        raise ValueError("Unexpected Tennessee index URL")
    if download:
        download_mrf(url, root / "idx", force=True)
    index = json.loads((root / "idx").read_bytes())
    day = index["last_updated_on"]
    if (
        day not in url
        or not -31 <= (date.fromisoformat(month) - date.fromisoformat(day)).days <= 62
    ):
        raise ValueError("Review Tennessee index date")
    # The index also lists separate behavioral, dental, and virtual contracts.
    codes = [
        code
        for code, (category, *_) in CODES.items()
        if category != "Outpatient mental health"
    ]

    def parse(task):
        link, part, header = task
        raw = root / link.split("/")[-1]
        if download:
            download_mrf(link, raw)
        meta = run_rust_ingest(raw, part, codes=codes, expected_network=header)
        if (
            meta["reporting_entity_name"] != "BlueCross BlueShield of Tennessee"
            or meta["last_updated_on"] != day
        ):
            raise ValueError("Review Tennessee medical file " + link)

    for letter in NETWORKS:
        files = links(index, letter)
        header = "B" + letter + "01"
        network = "Network " + letter
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            with ThreadPoolExecutor(4) as pool:
                list(
                    pool.map(
                        parse,
                        [
                            (link, folder / str(i), header)
                            for i, link in enumerate(files)
                        ],
                    )
                )
            merge(folder)
            n = 0
            for county, summary, groups in records(
                folder,
                cache,
                "TN",
                {PRODUCT},
                site,
                urgent=True,
                product=True,
                required_network=network,
                universal=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="BCBSTN" + letter,
                    carrier="BlueCross BlueShield of Tennessee · " + network,
                    networkName=header,
                    index=url,
                    source=files[0],
                    parts=len(files),
                    date=day,
                )
                yield county, summary, groups
                n += 1
            print("TN", network, n, flush=True)
            if not n:
                raise ValueError("No matched prices for " + network)

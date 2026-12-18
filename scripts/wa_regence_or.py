"""Stage Clark County Individual Connect and Legacy rates separately.

Run with uv run --frozen python scripts/wa_regence_or.py after county_plans.
The Oregon non-ASO index must list each on-exchange Clark County HIOS ID for
the source year under its filed network. Current-year rates are a proxy for
next year only within the same network. Never publish the provider IDs.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import httpx

from benefitpredict.carriers.regence import REGENCE_TIC_PAGE
from benefitpredict.regions.wa.king.services import all_codes
from benefitpredict.warehouse import download_mrf, get_parquet_dir, get_raw_dir, run_rust_ingest

INDEX = re.compile(
    r"https://tic-mrf\.regence\.com/mrf/current/\d{4}-\d{2}-\d{2}_"
    r"Regence%20BlueCross%20BlueShield%20of%20Oregon-non-ASO_index\.json"
)
NETWORKS = {
    "Individual Connect": {"ORCN": "wa_regence_or", "WRCN": "wa_regence_or_wrcn"},
    "Legacy": {"OLHP": "wa_regence_or_legacy"},
}


def select_files(index, plans):
    """Require local medical files explicitly associated with every HIOS plan."""
    selected = {}
    for network, codes in NETWORKS.items():
        ids = {plan["id"] for plan in plans if plan["carrier"] == "regence_or"
               and plan["name"].endswith(f"{network} Network")}
        if not ids:
            raise ValueError(f"No Clark {network} products in the catalog")
        matched = set()
        for block in index["reporting_structure"]:
            relevant = {p["plan_id"] for p in block["reporting_plans"]
                        if p.get("plan_id_type", "").lower() == "hios" and p.get("plan_market_type") == "individual"
                        and p["plan_id"] in ids and p["plan_name"].endswith(f"{network} Network")}
            if not relevant:
                continue
            files = [f for f in block.get("in_network_files", []) if f["description"] == f"Oregon - {network} (IZ)"]
            if not files:
                continue
            for code, folder in codes.items():
                pattern = rf"https://tic-mrf\.regence\.com/mrf/current/\d{{4}}-\d{{2}}-\d{{2}}_{code}_NonRLRX_in-network-rates\.json\.gz"
                urls = {f["location"] for f in files if re.fullmatch(pattern, f["location"].split("?")[0])}
                if len(urls) != 1:
                    raise ValueError(f"{network}: review {code} URLs")
                url = urls.pop()
                if selected.setdefault(folder, url).split("?")[0] != url.split("?")[0]:
                    raise ValueError(f"Different {code} files across plans")
            matched.update(relevant)
        if matched != ids:
            raise ValueError(f"{network}: missing Clark products {sorted(ids - matched)}")
    return selected


def stage(folder, url, staging):
    filename = Path(urlsplit(url).path).name
    # WRCN is shared with BlueShield. Share its raw monthly file only.
    raw = get_raw_dir() / ("regence" if "_WRCN_" in filename else "regence_or")
    path = download_mrf(url, raw / filename)
    meta = run_rust_ingest(path, staging / folder, codes=all_codes())
    if not all(meta[k] > 0 for k in ("provider_rows", "rate_rows", "rate_provider_rows")):
        raise ValueError(f"Empty ingest for {filename}")
    print(folder, filename, meta, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, help="Replay an Oregon non-ASO index")
    args = parser.parse_args()
    if args.index:
        index = json.loads(args.index.read_text())
    else:
        with httpx.Client(timeout=90, follow_redirects=True) as client:
            page = client.get(REGENCE_TIC_PAGE).raise_for_status().text
            url, = set(INDEX.findall(page))
            index = client.get(url).raise_for_status().json()
    # The December index was prepared in November. A January publication can
    # likewise carry a December preparation date, so use the file vintage.
    year, = {Path(urlsplit(f["location"]).path).name[:4]
             for group in index["reporting_structure"] for f in group.get("in_network_files", [])
             if re.search(r"_(?:OLHP|ORCN|WRCN)_NonRLRX_in-network-rates\.json\.gz$", urlsplit(f["location"]).path)}
    from benefitpredict.regions.wa import wa_data_root
    plans = json.loads((wa_data_root() / "clark/data/plans.json").read_text())[year]["plans"]
    urls = select_files(index, plans)
    root = get_parquet_dir()
    with TemporaryDirectory(dir=root) as tmp:
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(stage, folder, url, Path(tmp)) for folder, url in urls.items()]
            for job in jobs:
                job.result()
        for folder in urls:
            output = root / folder
            output.mkdir(exist_ok=True)
            for path in (Path(tmp) / folder).iterdir():
                path.replace(output / path.name)


if __name__ == "__main__":
    main()

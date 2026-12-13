"""County professional fees from Mountain Health CO-OP's multipart index."""

import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_hmhs import merge
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

BASE = "https://mrf.mmsanalytics.com/talon-mrf-generation/"
INDEX = BASE + "tocs/spyglass/mountain-health-co-op/"
PARTS = BASE + "mrfs/spyglass/mountain-health-co-op/"
PRODUCTS = {
    "32225MT009": ("MHPP", "Peak PPO"),
    "32225MT015": ("MHRM", "Rocky Mountain"),
    "38128ID010": ("MHLK", "LINK"),
    "38128ID016": ("MHAC", "ACCESS"),
}


def schedules(index):
    if index["reporting_entity_name"] != "mountain-health-co-op":
        raise ValueError("Wrong CO-OP issuer")
    standard = set()
    by_plan = defaultdict(list)
    for entry in index["reporting_structure"]:
        files = frozenset(f["location"] for f in entry["in_network_files"])
        for plan in entry["reporting_plans"]:
            pid = plan["plan_id"]
            if (
                plan["plan_market_type"] != "individual"
                or plan["plan_id_type"].lower() != "hios"
                or pid[:10] not in PRODUCTS
                or not re.fullmatch(r"\d{5}[A-Z]{2}\d{7}0[1-6]", pid)
            ):
                continue
            if pid.endswith("01"):
                standard.add(pid[:14])
            by_plan[pid[:14]].append(files)
    # Our UI matches base IDs. Keep only parts shared by all indexed
    # marketplace variants, including when Silver schedules differ.
    grouped = defaultdict(set)
    for pid in sorted(standard):
        files = frozenset.intersection(*by_plan[pid])
        if not files or any(
            not re.fullmatch(
                re.escape(PARTS)
                + r"\d{4}/\d{2}/\d+/\d{4}-\d\d-\d\d_mountain-health-co-op_\d+_in-network-rates.json.gz",
                url,
            )
            for url in files
        ):
            raise ValueError(f"Missing or invalid CO-OP rates for {pid}")
        grouped[pid[:10], files].add(pid)
    if {key for key, _ in grouped} != PRODUCTS.keys():
        raise ValueError("Missing CO-OP product")
    for (prefix, files), ids in grouped.items():
        code, network = PRODUCTS[prefix]
        yield code + min(ids)[-4:], prefix[5:7], network, ids, sorted(files)


def coop_rates(cache, download, site):
    root = cache / "mhcprices"
    root.mkdir(parents=True, exist_ok=True)
    toc = root / "toc"
    if download:
        download_mrf(INDEX + "toclist.json", toc, force=True)
    url = max(
        u
        for u in json.loads(toc.read_bytes())
        if re.fullmatch(
            re.escape(INDEX)
            + r"\d{4}-\d\d-\d\d_mountain-health-co-op_master_index.json",
            u,
        )
    )
    master = root / url.split("/")[-1]
    if download:
        download_mrf(url, master)
    batches = list(schedules(json.loads(master.read_bytes())))
    with TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)

        def ingest(link):
            path = root / "parts" / link.split("/")[-1]
            if download:
                download_mrf(link, path)
            folder = work / path.name
            meta = run_rust_ingest(path, folder, codes=list(CODES))
            if (
                meta["reporting_entity_name"] != "mountain-health-co-op"
                or not meta["provider_rows"]
            ):
                raise ValueError(link)
            return date.fromisoformat(meta["last_updated_on"])

        links = sorted({link for *_, files in batches for link in files})
        if len({s.split("/")[-1] for s in links}) != len(links):
            raise ValueError("Duplicate CO-OP filenames")
        with ThreadPoolExecutor(4) as pool:
            dates = set(pool.map(ingest, links))
        if len(dates) != 1:
            raise ValueError("Mixed CO-OP file dates")
        for code, state, network, ids, files in batches:
            folder = work / code
            folder.mkdir()
            for i, link in enumerate(files):
                (folder / str(i)).symlink_to(
                    (work / link.split("/")[-1]).resolve(), target_is_directory=True
                )
            merge(folder)
            for county, summary, groups in records(
                folder,
                cache,
                state,
                ids,
                site,
                supplement=state == "ID",
                required_network=network,
            ):
                summary.update(
                    schedule=code,
                    carrier="Mountain Health CO-OP · " + network,
                    date=min(dates).isoformat(),
                    index=url,
                    parts=len(files),
                )
                yield county, summary, groups

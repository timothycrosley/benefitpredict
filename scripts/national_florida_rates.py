"""Florida Blue's local individual medical networks, excluding rental files."""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

BASE = "https://d1hgtx7rrdl2cn.cloudfront.net/mrf/"
INDEX = BASE + "toc/FloridaBlue_Health-Insurance-Issuer_index.json"
# File identifier, HIOS family in the index, network in the plan catalog.
NETWORKS = {
    "BCR": ("BlueCare", "BlueCare"),
    "IBO": ("BlueOptions", "NetworkBlue"),
    "MBI": ("myBlue", "myBlue"),
}


def schedules(index):
    if (
        index["reporting_entity_name"] != "FloridaBlue"
        or index["reporting_entity_type"] != "Health Insurance Issuer"
    ):
        raise ValueError("Expected Florida Blue issuer index")
    found = defaultdict(set)
    for row in index["reporting_structure"]:
        urls = {
            entry["location"]
            for entry in row.get("in_network_files", [])
            if entry["location"].startswith(BASE + "inn/")
        }
        if not urls:
            continue
        for p in row["reporting_plans"]:
            if (
                p["plan_market_type"] != "individual"
                or p["plan_id_type"] != "hios"
                or p.get("issuer_name") != "Florida Blue"
                or not re.fullmatch(r"(?:30252|16842)FL\d{3}", p["plan_id"])
            ):
                continue
            for tag, (name, _) in NETWORKS.items():
                if p["plan_name"] != name:
                    continue
                url = BASE + "inn/FloridaBlue_" + tag + "_in-network-rates.json.gz"
                if urls != {url}:
                    raise ValueError("Unexpected medical network for " + name)
                found[tag, url].add(p["plan_id"])
    if len(found) != len(NETWORKS):
        raise ValueError("Incomplete Florida Blue product index")
    return found


def florida_rates(cache, download, site, month):
    root = cache / "fl"
    root.mkdir(exist_ok=True, parents=True)
    if download:
        download_mrf(INDEX, root / "toc", force=True)
    index = json.loads((root / "toc").read_bytes())
    day = date.fromisoformat(index["last_updated_on"])
    if not -31 <= (date.fromisoformat(month) - day).days <= 62:
        raise ValueError("Review Florida Blue index date")
    for (tag, url), ids in schedules(index).items():
        name, network = NETWORKS[tag]
        raw = root / url.split("/")[-1]
        if download:
            download_mrf(url, raw)
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            header = "MyBlue" if tag == "MBI" else name
            meta = run_rust_ingest(
                raw, folder, codes=list(CODES), expected_network=header
            )
            if (
                meta["reporting_entity_name"] != "Florida Blue"
                or abs((day - date.fromisoformat(meta["last_updated_on"])).days) > 31
            ):
                raise ValueError("Review Florida Blue file " + tag)
            n = 0
            for county, summary, groups in records(
                folder,
                cache,
                "FL",
                ids,
                site,
                product=True,
                required_name=name + " ",
                required_network=network,
                universal=True,
                urgent=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="FLBLUE" + tag,
                    carrier="Florida Blue · " + name,
                    networkName=header,
                    index=INDEX,
                    source=url,
                    date=meta["last_updated_on"],
                )
                yield county, summary, groups
                n += 1
            print(name, n, flush=True)
            if not n:
                raise ValueError("No Florida Blue provider matches for " + name)

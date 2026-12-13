"""Build county medical schedules by network, excluding rental networks."""

import argparse
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from national_coop_rates import PRODUCTS, coop_rates
from national_hmhs import NETWORKS, regional_rates
from national_moda import records
from national_rates import CODES, US, save

from benefitpredict.warehouse import download_mrf, run_rust_ingest

BASE = "https://tic-mrf.regence.com/mrf/current/"
PAGES = {
    "bridge": "https://www.bridgespanhealth.com/transparency-in-coverage/",
    "regence": "https://www.regence.com/transparency-in-coverage/",
}
ISSUERS = {
    "44648ID": (
        "Regence BlueShield of Idaho, Inc.",
        {"IDCN": "Regence Individual Connect", "IPPO": "Regence Idaho PPO"},
    ),
    "22013UT": (
        "Regence BlueCross BlueShield of Utah",
        {"UTCN": "Regence Individual Connect"},
    ),
    "34541UT": ("BridgeSpan Health Company", {"UTVN": "BridgeSpan Individual Value"}),
    "63474OR": ("BridgeSpan Health Company", {"ORVN": "BridgeSpan Individual Value"}),
    "77969OR": (
        "Regence BlueCross BlueShield of Oregon",
        {
            "OLHP": "Regence Legacy Health Partners",
            "ORCN": "Regence Individual Connect",
        },
    ),
}


def schedules(index, prefix, month):
    issuer, labels = ISSUERS[prefix]
    if index["reporting_entity_name"] != issuer:
        raise ValueError("Unexpected reporting entity")
    found = {}
    for entry in index["reporting_structure"]:
        urls = {item["location"] for item in entry.get("in_network_files", [])}
        for code in labels:
            url = f"{BASE}{month}_{code}_NonRLRX_in-network-rates.json.gz"
            if url not in urls:
                continue
            for plan in entry["reporting_plans"]:
                pid = plan["plan_id"]
                if not (
                    plan["plan_market_type"] == "individual"
                    and plan["plan_id_type"] == "hios"
                    and plan["issuer_name"] == issuer
                    and re.fullmatch(prefix + r"\d{7}", pid)
                ):
                    continue
                if found.setdefault(pid, (code, url)) != (code, url):
                    raise ValueError(f"Multiple local networks for {pid}")
    for code in labels:
        ids = {pid for pid, (key, url) in found.items() if key == code}
        if not ids:
            raise ValueError(f"Missing schedule {code}")
        yield code, found[min(ids)][1], ids


def build(cache, download, site=US, month=None):
    root = cache / "cambia"
    root.mkdir(exist_ok=True, parents=True)

    def fetch(url, name=None):
        path = root / (name or url.split("/")[-1])
        if download:
            download_mrf(url, path, force=bool(name))
        return path

    pages = {k: fetch(url, k).read_text() for k, url in PAGES.items()}
    summaries = defaultdict(list)
    target = site / "prices/networks"
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        for prefix, (issuer, labels) in ISSUERS.items():
            state = prefix[-2:]
            bridge = issuer.startswith("BridgeSpan")
            suffix = (
                quote(issuer, safe=",")
                + ("-" + state if bridge else "")
                + "-non-ASO_index.json"
            )
            page = pages["bridge" if bridge else "regence"]
            index_month = max(
                re.findall(
                    re.escape(BASE) + r"(\d{4}-\d\d-01)_" + re.escape(suffix), page
                )
            )
            url = f"{BASE}{index_month}_{suffix}"
            index = json.loads(fetch(url).read_bytes())
            for code, source, ids in schedules(index, prefix, index_month):
                with TemporaryDirectory(dir=root) as work:
                    folder = Path(work)
                    stats = run_rust_ingest(fetch(source), folder, codes=list(CODES))
                    if (
                        stats["reporting_entity_name"] != "Cambia Health Solutions"
                        or not stats["provider_rows"]
                    ):
                        raise ValueError(source)
                    count = 0
                    for county, summary, groups in records(
                        folder, cache, state, ids, site, supplement=state == "OR"
                    ):
                        summary.update(
                            schedule=code,
                            carrier=labels[code]
                            + (" county benchmark" if state == "ID" else ""),
                            date=stats["last_updated_on"],
                            index=url,
                            source=source,
                        )
                        # Idaho's 2027 catalog has local identifiers. Use only
                        # counties with a confirmed historical schedule.
                        if state == "ID":
                            summary.update(benchmarkOnly=True, plans=[])
                        else:
                            save(stage / "groups" / code / f"{county}.json", groups)
                        summaries[county].append(summary)
                        count += 1
                    print(code, count, flush=True)
                    if not count:
                        raise ValueError(f"No prices for {code}")
        for network in NETWORKS:
            count = 0
            for county, summary, groups in regional_rates(
                cache, download, site, network, month
            ):
                summaries[county].append(summary)
                save(stage / "groups" / network.code / f"{county}.json", groups)
                count += 1
            if not count:
                raise ValueError(f"No prices for {network.name}")
            print(network.code, count, flush=True)
        found = set()
        for county, summary, groups in coop_rates(cache, download, site):
            summaries[county].append(summary)
            found.update(pid[:10] for pid in summary["plans"])
            save(stage / "groups" / summary["schedule"] / f"{county}.json", groups)
        if found != PRODUCTS.keys():
            raise ValueError(f"Missing local CO-OP rates for {PRODUCTS.keys() - found}")
        catalog_path = site / "prices/index.json"
        catalog = json.loads(catalog_path.read_bytes())
        if CODES.keys() != catalog["codes"].keys():
            raise ValueError("Rebuild rate catalog first")
        for county, rows in summaries.items():
            save(stage / f"{county}.json", rows)
        shutil.copytree(stage, target, dirs_exist_ok=True)
        for old in target.rglob("?????.json"):
            if not (stage / old.relative_to(target)).exists():
                old.unlink()
        catalog["networks"] = sorted(summaries)
        save(catalog_path, catalog)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--month", help="HMHS index date, YYYY-MM-01")
    args = parser.parse_args()
    build(args.cache, args.download, month=args.month)

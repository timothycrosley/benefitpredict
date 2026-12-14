"""Louisiana Blue individual professional prices by network set."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import records, resolve_billing_names
from national_rates import CODES
from national_sapphire import archive
from national_sparq_rates import fetch, publication

from benefitpredict.warehouse import download_mrf, run_rust_ingest

PAGE = "https://mrf.bcbsla.com/"
BASE = "https://bcbsla.sapphiremrfhub.com/"
BLUE = "Blue Cross and Blue Shield of Louisiana"
# Marketplace product, marketplace network, provider-reference network.
NETWORKS = {
    "H008": ("19636LA022", "HMO Louisiana HMO/POS Statewide", "HMO"),
    "H009": ("19636LA023", "Community Blue HMO/POS", "COMMUNITY BLUE HMO"),
    "H010": ("19636LA024", "Blue Connect HMO/POS", "BLUE CONNECT HMO"),
    "H017": ("19636LA059", "Signature Blue HMO/POS", "SIGNATURE BLUE"),
    "H027": ("19636LA061", "Precision Blue HMO/POS", "Precision Blue HMO"),
    "P001": ("97176LA035", "PPO Vision Dental", "Preferred Care PPO"),
    "P019": ("97176LA034", "PPO Vision Dental", "Preferred Care PPO"),
}


def indexes(html, month):
    found = {}
    for period, day, group in set(
        re.findall(
            r'href="'
            + re.escape(BASE)
            + r'tocs/(\d{6})/(\d{4}-\d\d-\d\d)_(hmola|lahsic)_index.json"',
            html,
        )
    ):
        publication(day, month)
        if period != day[:7].replace("-", "") or group in found:
            raise ValueError("Review Louisiana Blue index date")
        found[group] = (day, BASE + f"tocs/{period}/{day}_{group}_index.json")
    if set(found) != {"hmola", "lahsic"}:
        raise ValueError("Missing Louisiana Blue index")
    return found


def schedules(index, day, group):
    if (
        index["reporting_entity_name"] != group.upper()
        or index["last_updated_on"] != day
    ):
        raise ValueError("Louisiana Blue index mismatch")
    period = day[:7].replace("-", "")
    expected = {
        tag for tag in NETWORKS if tag.startswith("H" if group == "hmola" else "P")
    }
    by_plan = {}
    result = {}
    for row in index["reporting_structure"]:
        plans = [
            p
            for p in row["reporting_plans"]
            if p["plan_market_type"] == "Individual"
            and p["plan_id_type"] == "HIOS"
            and p["issuer_name"] == BLUE
        ]
        if not plans:
            continue
        for link in row["in_network_files"]:
            url = link["location"]
            # Other rows link national, dental and vision networks.
            if "_ffs_" not in url:
                continue
            match = re.fullmatch(
                re.escape(BASE + "mrfs/" + period + "/")
                + r"(\d{4}-\d\d-\d\d)_bcbsla_([HP]\d{3})_ffs_in-network\.json\.gz",
                url,
            )
            if not match or match[2] not in expected:
                raise ValueError("Unexpected Louisiana Blue individual file")
            stamp, tag = match.groups()
            publication(stamp, day)
            if (
                link["description"].strip()
                != "Contains INN rates for Network Set " + tag
            ):
                raise ValueError("Check Louisiana Blue network set")
            source, ids = result.setdefault(tag, (url, set()))
            if source != url:
                raise ValueError("Multiple files for Louisiana Blue network")
            for p in plans:
                pid = p["plan_id"]
                if (
                    tag not in p["plan_name"].split()
                    or by_plan.setdefault(pid, tag) != tag
                ):
                    raise ValueError("Conflicting Louisiana Blue plan network")
                if pid[:10] == NETWORKS[tag][0] and re.fullmatch(r"\d{5}LA\d{7}", pid):
                    ids.add(pid)
    if result.keys() != expected or not all(ids for _, ids in result.values()):
        raise ValueError("Missing Louisiana Blue schedules")
    return result


def lablue_rates(cache, download, site, month):
    root = cache / "lablue"
    root.mkdir(exist_ok=True, parents=True)
    page = root / "page"
    if download:
        download_mrf(PAGE, page, force=True)
    catalog = [
        p
        for f in (site / "data/LA").glob("*.json")
        for p in json.loads(f.read_bytes())["plans"]
    ]
    for group, (day, index) in sorted(indexes(page.read_text(), month).items()):
        links = schedules(
            json.loads(fetch(root, index, download, True).read_bytes()), day, group
        )
        for tag, (url, ids) in sorted(links.items(), reverse=True):
            _, network, header = NETWORKS[tag]
            issuer, kind = (
                ("HMO Louisiana", "POS") if group == "hmola" else (BLUE, "PPO")
            )
            if any(
                p["id"] in ids
                and (p["issuer"], p["type"], p["network"]) != (issuer, kind, network)
                for p in catalog
            ):
                raise ValueError("Review Louisiana Blue catalog network")
            with TemporaryDirectory(dir=root) as tmp:
                folder = Path(tmp)
                path = archive(root, url, download)
                stats = run_rust_ingest(
                    path,
                    folder,
                    codes=list(CODES),
                    expected_network=header,
                    filter_network=True,
                    outpatient_only=True,
                )
                stamp = stats["last_updated_on"]
                if (
                    stats["reporting_entity_name"] != "bcbsla"
                    or stamp != path.name[:10]
                    or not stats["provider_rows"]
                ):
                    raise ValueError("Check Louisiana Blue rate file")
                resolve_billing_names(folder, cache)
                count = 0
                for county, summary, groups in records(
                    folder,
                    cache,
                    "LA",
                    ids,
                    site,
                    required_network=network,
                    unique_only=True,
                    fee_fallback=True,
                    urgent=True,
                ):
                    if not summary["related"]:
                        continue
                    summary.update(
                        schedule="LABLUE" + tag,
                        carrier="Louisiana Blue · " + header,
                        date=stamp,
                        index=index,
                        source=url,
                        networkName=header,
                    )
                    yield county, summary, groups
                    count += 1
                if not count:
                    raise ValueError("No matching Louisiana Blue rates for " + tag)
                print(tag, count, "parishes", flush=True)

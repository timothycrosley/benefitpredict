"""HealthPartners plan IDs and Rhode Island Direct product networks."""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote
from zipfile import ZipFile

from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

HP = "https://mrfproddestinationdata.blob.core.windows.net/mrf-output/"
ENTITY = "Merative on behalf of HealthPartners"
RI = "Blue Cross & Blue Shield of Rhode Island"
RI_INDEX = "https://steu2prdpblic01.blob.core.windows.net/price-transparency/index/"
RI_FILES = "https://api.bcbsri.com/public/price-transparency/"
DIRECT = {
    "DRP1": (
        "Standard/Patient Center Medical Home",
        "National network",
        ("VantageBlue Direct", "BasicBlue Direct", "BlueSolutions for HSA Direct"),
    ),
    "BDA1": (
        "BlueCHiP Direct Advance with PCMH",
        "Narrow Rhode Island network",
        ("BlueCHiP Direct Advance",),
    ),
    "BCD1": (
        "BlueCHiP with PCMH Network Set",
        "Rhode Island only",
        ("BlueCHiP Direct",),
    ),
}
NETWORKS = {
    "NE-WI-Focused+Oak": {"Oak"},
    "NE-WI-Select": {"NE WI Select"},
    "Open-Access+Simplica": {"Atlas", "Alpine"},
    "Achieve-Small-Employer+Peak": {"Peak"},
    "Cornerstone": {"Cornerstone"},
    "HP-Select": {"Select ACO"},
}


def partner_files(index, month):
    if index["reporting_entity_name"] != ENTITY or index["last_updated_on"] != month:
        raise ValueError("Review HealthPartners index")
    result = defaultdict(set)
    seen = {}
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            pid = p["plan_id"]
            if (
                p["plan_market_type"] != "individual"
                or p["plan_id_type"].lower() != "hios"
                or p["issuer_name"] != "HealthPartners"
                or not re.fullmatch(r"(?:20173WI|79888MN|85654MN)\d{7}", pid)
            ):
                continue
            (link,) = [
                x["location"]
                for x in row["in_network_files"]
                if x["description"] == "In-Network file"
            ]
            if seen.setdefault(pid, link) != link:
                raise ValueError("Multiple networks for " + pid)
            if link not in {
                HP
                + month
                + "_HealthPartners_"
                + n.replace("+", "%2B")
                + "_in-network-rates.zip"
                for n in NETWORKS
            }:
                raise ValueError(link)
            result[link].add(pid)
    if not result:
        raise ValueError("Missing HealthPartners plans")
    return result


def direct_files(index, month):
    if index["reporting_entity_name"] != RI:
        raise ValueError("Review BCBSRI index")
    links = defaultdict(set)
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if (
                p["plan_market_type"] != "individual"
                or p["plan_id_type"].lower() != "hios"
                or p["issuer_name"] != RI
            ):
                continue
            name = p["plan_name"].split(":")[0]
            (link,) = [
                x["location"]
                for x in row["in_network_files"]
                if x["description"] == "in-network file"
            ]
            links[name].add(link)
    for code, (header, network, families) in DIRECT.items():
        url = RI_FILES + month[:7] + "_370_" + code + "_in-network-rates.json.gz"
        if any(links[f] != {url} for f in families):
            raise ValueError("Review BCBSRI " + code)
        yield url, code, header, network, families


def partner_rates(cache, download, site, month):
    root = cache / "partners"
    root.mkdir(parents=True, exist_ok=True)

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        return path

    def ingest(path, folder, entity, header):
        stats = run_rust_ingest(
            path, folder, codes=list(CODES), expected_network=header
        )
        stamp = stats["last_updated_on"]
        age = (date.fromisoformat(month) - date.fromisoformat(stamp)).days
        if stats["reporting_entity_name"] != entity or (
            not stamp.startswith(month[:7]) and not (entity == RI and 0 < age <= 31)
        ):
            raise ValueError(path)
        return stamp

    url = RI_INDEX + month[:7] + "_BCBSRI_index.json"
    for link, code, header, network, families in direct_files(
        json.loads(fetch(url).read_bytes()), month
    ):
        ids = {
            p["id"]
            for f in (site / "data/RI27").glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["issuer"] == RI
            and p["network"] == network
            and p["name"].startswith(families)
            and (code != "BCD1" or not p["name"].startswith("BlueCHiP Direct Advance"))
        }
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            stamp = ingest(fetch(link), folder, RI, header)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                "RI",
                ids,
                site,
                supplement=True,
                required_network=network,
                urgent=True,
                universal=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="BCBSRI" + code,
                    index=url,
                    source=link,
                    date=stamp,
                    carrier=RI,
                    networkName=header,
                    issuerNetwork=True,
                )
                yield county, summary, groups
                count += 1
            print(code, count, flush=True)
            if not count:
                raise ValueError(code)
    url = HP + month + "_HealthPartners-INN_index.json"
    for link, ids in sorted(
        partner_files(json.loads(fetch(url).read_bytes()), month).items()
    ):
        path = fetch(link)
        stem = unquote(path.stem)
        name = stem.split("_")[2]
        header = "HealthPartners_" + name
        with ZipFile(path) as z:
            if z.namelist() != [stem + ".json"]:
                raise ValueError(path)
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            stamp = ingest(path, folder, ENTITY, header)
            count = 0
            for state in sorted({pid[5:7] for pid in ids}):
                local = {
                    p["id"]
                    for f in (site / "data" / state).glob("*.json")
                    for p in json.loads(f.read_bytes())["plans"]
                    if p["id"] in ids
                    and p["issuer"].startswith("HealthPartners")
                    and p["network"] in NETWORKS[name]
                }
                if not local:
                    continue
                for county, summary, groups in records(
                    folder, cache, state, local, site, urgent=True
                ):
                    if not summary["related"]:
                        continue
                    summary.update(
                        schedule="HPART" + re.sub("[^a-zA-Z]", "", name),
                        index=url,
                        source=link,
                        date=stamp,
                        carrier="HealthPartners",
                        networkName=header,
                    )
                    yield county, summary, groups
                    count += 1
            print(name, count, flush=True)
            if not count:
                raise ValueError(header)

"""Match New York exchange products and named New England networks."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from national_moda import records
from national_rates import CODES

from benefitpredict.carriers.ambetter import CENTENE_TIC_PAGE
from benefitpredict.warehouse import download_mrf, run_rust_ingest

CENTENE = (
    "https://www.centene.com/content/dam/centene/Centene%20Corporate/json/DOCUMENT/"
)
HP = "https://eusprdtransparencymrfp32.blob.core.windows.net/hphc/"
INC = "Harvard Pilgrim Health Care Inc."
NE = "Harvard Pilgrim Health Care of New England"
HP_NETWORKS = {
    "MA": (
        "36046",
        {
            "HMO": "Harvard Pilgrim Health Care Full Network - HMO",
            "HMO - Flex": "Harvard Pilgrim Health Care Full Network - HMO - FLEX",
        },
    ),
    "ME": (
        "96667",
        {"HMO": "HMO", "Maines Choice Plus HMO": "Maine's Choice Plus HMO"},
    ),
    "NH": (
        "59025",
        {"NH Local HMO": "NH Local HMO", "NH Local Choice HMO": "NH Local Choice HMO"},
    ),
}


def pilgrim_file(index, month, issuer, prefix, network):
    if index["reporting_entity_name"] != issuer or not index[
        "last_updated_on"
    ].startswith(month[:7]):
        raise ValueError("Review Harvard Pilgrim index")
    links = set()
    for item in index["reporting_structure"]:
        if not any(
            p["plan_id_type"].lower() == "hios"
            and p["plan_id"] == prefix
            and p["plan_market_type"] == "individual"
            and p["plan_name"] == network
            and p["issuer_name"] == issuer
            for p in item["reporting_plans"]
        ):
            continue
        for f in item["in_network_files"]:
            if f["description"] == "in-network file" and f["location"].startswith(HP):
                links.add(f["location"])
    (link,) = links
    if not re.fullmatch(
        re.escape(HP + month) + r"_A\d+-P1_in-network-rates\.zip", link
    ):
        raise ValueError(link)
    return link


def northeast_rates(cache, download, site, month):
    root = cache / "northeast"
    root.mkdir(exist_ok=True, parents=True)

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path, force=url == CENTENE_TIC_PAGE)
        return path

    page = fetch(CENTENE_TIC_PAGE).read_text()
    url = CENTENE + max(re.findall(r"\d{4}-\d\d-\d\d_fidelis_index\.json", page))
    index = json.loads(fetch(url).read_bytes())
    entity = "Centene Management Company LLC"
    if index["reporting_entity_name"] != entity or not index[
        "last_updated_on"
    ].startswith(month[:7]):
        raise ValueError("Review Fidelis index")
    ids = set()
    sources = set()
    for item in index["reporting_structure"]:
        plans = {
            p["plan_id"]
            for p in item["reporting_plans"]
            if p["plan_id_type"] == "hios"
            and p["plan_market_type"] == "individual"
            and p["issuer_name"] == "Fidelis Care"
            and re.fullmatch(r"25303NY\d{3}", p["plan_id"])
        }
        if plans:
            ids.update(plans)
            sources.update(x["location"] for x in item["in_network_files"])
    (source,) = sources
    if not re.fullmatch(
        re.escape(CENTENE)
        + r"\d{4}-\d\d-\d\d_centene-management-company-llc_fidelis-ex_in-network\.json",
        source,
    ):
        raise ValueError(source)
    with TemporaryDirectory(dir=root) as work:
        folder = Path(work)
        stats = run_rust_ingest(fetch(source), folder, codes=list(CODES))
        if stats["reporting_entity_name"] != entity or not stats[
            "last_updated_on"
        ].startswith(month[:7]):
            raise ValueError(source)
        count = 0
        for county, summary, groups in records(
            folder, cache, "NY", ids, site, supplement=True, product=True, urgent=True
        ):
            if summary["related"]:
                summary.update(
                    schedule="FIDNY",
                    carrier="Fidelis Care",
                    date=stats["last_updated_on"],
                    index=url,
                    source=source,
                )
                yield county, summary, groups
                count += 1
        print("NY Fidelis", count, flush=True)
        if not count:
            raise ValueError("No Fidelis matches")

    for state, (prefix, labels) in HP_NETWORKS.items():
        issuer = NE if state == "NH" else INC
        suffix = "of-New-England-HPHCNE" if issuer == NE else "Inc-HPHC"
        url = HP + month + "_Harvard-Pilgrim-Health-Care-" + suffix + "_index.json"
        index = json.loads(fetch(url).read_bytes())
        ids = {
            p["id"]
            for f in (site / "data" / state).glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["id"].startswith(prefix + state)
            and p["issuer"].startswith("Harvard Pilgrim")
        }
        for header, network in labels.items():
            source = pilgrim_file(index, month, issuer, prefix, header)
            path = fetch(source)
            with ZipFile(path) as z:
                if z.namelist() != [path.stem + ".json"]:
                    raise ValueError(path)
            with TemporaryDirectory(dir=root) as work:
                folder = Path(work)
                stats = run_rust_ingest(
                    path, folder, codes=list(CODES), expected_network=header
                )
                if stats["reporting_entity_name"] != INC or not stats[
                    "last_updated_on"
                ].startswith(month[:7]):
                    raise ValueError(source)
                count = 0
                for county, summary, groups in records(
                    folder,
                    cache,
                    state,
                    ids,
                    site,
                    required_network=network,
                    fee_schedule=True,
                    urgent=True,
                ):
                    if not summary["related"]:
                        continue
                    code = "HPHC" + state + path.name.split("_")[1].split("-")[0]
                    summary.update(
                        schedule=code,
                        carrier="Harvard Pilgrim · Fee schedule",
                        date=stats["last_updated_on"],
                        networkName=header,
                        feeSchedule=True,
                        issuerNetwork=True,
                        index=url,
                        source=source,
                    )
                    yield county, summary, groups
                    count += 1
                print(state, header, count, flush=True)
                if not count:
                    raise ValueError("No matches for " + header)

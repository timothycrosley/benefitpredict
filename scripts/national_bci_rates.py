"""Blue Cross of Idaho exchange professional rates by local provider network."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import records, resolve_billing_names
from national_rates import CODES
from national_sapphire import archive
from national_sparq_rates import fetch, publication

from benefitpredict.warehouse import download_mrf, run_rust_ingest

PAGE = "https://bci.sapphiremrfhub.com/"
ISSUER = "Blue Cross of Idaho"
NETWORKS = {
    "QHP-Metro-MVN-East": ("MVN East", "Mountain View Network"),
    "QHP-Metro-CPN-North-Central": ("CPN North Central", "Clearwater Provider Network"),
    "QHP-Metro-PQA-Southeast": ("PQA Southeast", "Patient Quality Alliance"),
    "QHP-Hometown-North": ("Hometown North", "Hometown North Provider Network"),
    "QHP-CarePoint-SLHP-Southwest": ("SLHN", "St. Luke's Health Partners"),
    "QHP-Hometown-East": ("Hometown East", "Hometown East Provider Network"),
    "QHP-Metro-IDID-Southwest": ("IDID Southwest", "Independent Doctors of Idaho"),
    "QHP-Hometown-Southwest": (
        "Hometown Southwest",
        "Hometown Southwest Provider Network",
    ),
}


def index_url(html, month):
    links = set(
        re.findall(
            r'href="'
            + re.escape(PAGE)
            + r'tocs/(\d{6})/(\d{4}-\d\d-\d\d)_blue-cross-of-idaho_index.json"',
            html,
        )
    )
    ((period, day),) = links
    publication(day, month)
    if period != day[:7].replace("-", ""):
        raise ValueError("Review Idaho publication period")
    return day, PAGE + f"tocs/{period}/{day}_blue-cross-of-idaho_index.json"


def schedules(index, day):
    if index["reporting_entity_name"] != ISSUER or index["last_updated_on"] != day:
        raise ValueError("Review Idaho index")
    period = day[:7].replace("-", "")
    result = {}
    by_plan = {}
    for row in index["reporting_structure"]:
        plans = [
            p
            for p in row["reporting_plans"]
            if p["plan_market_type"] == "Individual"
            and p["plan_id_type"] == "HIOS"
            and p["issuer_name"] == ISSUER
            and re.fullmatch(r"61589ID236\d{4}", p["plan_id"])
        ]
        if not plans:
            continue
        for link in row["in_network_files"]:
            url = link["location"]
            if "_ffs_" not in url:
                continue
            match = re.fullmatch(
                re.escape(PAGE + "mrfs/" + period + "/")
                + r"(\d{4}-\d\d-\d\d)_BCI_(QHP-[A-Za-z-]+)_ffs_in-network\.json\.gz",
                url,
            )
            if not match or match[2] not in NETWORKS:
                raise ValueError("Review Idaho exchange network file")
            stamp, header = match.groups()
            publication(stamp, day)
            source, ids = result.setdefault(header, (url, set()))
            if source != url:
                raise ValueError("Ambiguous Idaho schedule")
            for plan in plans:
                pid = plan["plan_id"]
                if (
                    plan["plan_name"].partition(" - ")[2].replace(" ", "-") != header
                    or by_plan.setdefault(pid, header) != header
                ):
                    raise ValueError("Conflicting Idaho plan network")
                ids.add(pid)
    if result.keys() != NETWORKS.keys():
        raise ValueError("Incomplete Idaho index")
    return result


def crosscheck(site, ids, header):
    network, prior = NETWORKS[header]
    matched = set()
    for f in (site / "data/ID").glob("*.json"):
        for p in json.loads(f.read_bytes())["plans"]:
            if p["id"] in ids:
                if (
                    p["network"] != prior
                    or p["type"] != "POS"
                    or p["issuer"] != "Blue Cross of Idaho Health Service, Inc."
                ):
                    raise ValueError("Review prior Idaho network")
                matched.add(p["id"])
    for f in (site / "data/ID27").glob("*.json"):
        for p in json.loads(f.read_bytes())["plans"]:
            if p["id"] in matched and (
                p["network"] != network or p["issuer"] != ISSUER
            ):
                raise ValueError("Review current Idaho network")
    return matched


def bci_rates(cache, download, site, month):
    root = cache / "bci"
    root.mkdir(exist_ok=True, parents=True)
    page = root / "page"
    if download:
        download_mrf(PAGE, page, force=True)
    day, index = index_url(page.read_text(), month)
    links = schedules(json.loads(fetch(root, index, download, True).read_bytes()), day)
    for header, (url, ids) in links.items():
        network = NETWORKS[header][0]
        eligible = crosscheck(site, ids, header)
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
                stats["reporting_entity_name"] != "BCI"
                or stamp != path.name[:10]
                or not stats["provider_rows"]
            ):
                raise ValueError("Check Idaho rate file")
            resolve_billing_names(folder, cache)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                "ID",
                eligible,
                site,
                supplement=True,
                required_network=network,
                unique_only=True,
                fee_fallback=True,
                urgent=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="BCI" + network.replace(" ", ""),
                    carrier=ISSUER + " · " + network,
                    date=stamp,
                    index=index,
                    source=url,
                    networkName=header,
                )
                yield county, summary, groups
                count += 1
            if not count:
                raise ValueError("No matching Idaho rates for " + header)
            print(header, count, "counties", flush=True)

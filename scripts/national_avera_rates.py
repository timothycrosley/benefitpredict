"""Avera exchange schedules by product family, network and rating area."""

import hashlib
import json
import re
import ssl
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

PAGE = "https://portaldocs.avera.org/machinereadablefiles/"
ENTITY = "Avera Health Plans, Inc."
MARKETS = {
    ("SD", "ConnectPlus"): (
        "60536SD008",
        "Avera Health Plans South Dakota EPO Network",
    ),
    ("SD", "DirectConnect"): (
        "60536SD006",
        "Avera Health Plans South Dakota Direct Network",
    ),
    ("IA", "ConnectPlus"): ("74980IA007", "Avera Health Plans Iowa EPO Network"),
}


def avera_tls(root):
    # The December server omits the intermediate in its certificate chain.
    # Complete the chain locally and require verification to a system root.
    cert = root / "intermediate.crt"
    download_mrf(
        "https://cacerts.digicert.com/DigiCertG5TLSRSA4096SHA3842021CA1-1.crt", cert
    )
    der = cert.read_bytes()
    if (
        hashlib.sha256(der).hexdigest()
        != "c6270a150691fbe190d831f5139bdfeecf7b298b4fa0ca17306a69d7e91e7ba2"
    ):
        raise ValueError("Review Avera intermediate certificate")
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.load_verify_locations(cadata=der)
    return ctx


def schedules(index, month, page):
    if index["reporting_entity_name"] != ENTITY or index["last_updated_on"] != month:
        raise ValueError("Review Avera index")
    result = defaultdict(set)
    areas = defaultdict(set)
    for row in index["reporting_structure"]:
        for plan in row["reporting_plans"]:
            if (
                plan["plan_market_type"] != "individual"
                or plan["issuer_name"] != "Avera Health Plans"
                or plan["plan_name"] != "Avera Health Plans: Individual On Exchange"
            ):
                continue
            match = re.fullmatch(
                r"On Exchange (ConnectPlus|DirectConnect) .+ (SD|IA) RA(\d+)",
                plan["plan_sponsor_name"],
            )
            if not match:
                continue
            family, state, area = match.groups()
            if (state, family) not in MARKETS:
                continue
            # The index uses an obsolete /Avera/ path. Require the identical
            # dated filename in the insurer's public download listing.
            (url,) = [
                entry["location"]
                for entry in row["in_network_files"]
                if entry["description"] == "in-network file"
            ]
            if not re.fullmatch(
                re.escape(PAGE)
                + r"(?:Avera/)?InNetwork/"
                + re.escape(month)
                + r"_Avera-Health-Plans_[A-Za-z0-9-]+_in-network-rates\.json",
                url,
            ):
                raise ValueError(url)
            link = PAGE + "InNetwork/" + url.split("/")[-1]
            if f'href="{link}"' not in page:
                raise ValueError("Unlisted Avera rate file")
            result[family].add(link)
            areas[state, family].add(area)
    if areas.keys() != MARKETS.keys() or any(len(v) != 1 for v in result.values()):
        raise ValueError("Missing or conflicting Avera exchange schedules")
    return {name: links.pop() for name, links in result.items()}, areas


def avera_rates(cache, download, site, month):
    root = cache / "avera"
    root.mkdir(parents=True, exist_ok=True)
    verify = avera_tls(root) if download else None

    def fetch(url):
        path = root / (url.split("/")[-1] or "listing.html")
        if download:
            download_mrf(url, path, verify=verify, force=url == PAGE)
        return path

    url = PAGE + "InNetwork/" + month + "_Avera-Health-Plans_index.json"
    links, areas = schedules(
        json.loads(fetch(url).read_bytes()), month, fetch(PAGE).read_text()
    )
    for family, link in sorted(links.items()):
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            stats = run_rust_ingest(
                fetch(link),
                folder,
                codes=list(CODES),
                expected_network=family,
                filter_network=True,
            )
            if (
                stats["last_updated_on"] != month
                or stats["reporting_entity_name"] != ENTITY
            ):
                raise ValueError(link)
            count = 0
            for (state, label), (prefix, network) in MARKETS.items():
                if label != family:
                    continue
                directory = json.loads((site / "data" / (state + ".json")).read_bytes())
                ids = {
                    p["id"]
                    for path in (site / "data" / state).glob("*.json")
                    for p in json.loads(path.read_bytes())["plans"]
                    if p["issuer"] == "Avera Health Plans"
                    and p["id"].startswith(prefix)
                    and p["name"].startswith(family + " ")
                    and p["network"] == network
                }
                for county, summary, groups in records(
                    folder,
                    cache,
                    state,
                    ids,
                    site,
                    required_network=network,
                    required_name=family + " ",
                    universal=True,
                    urgent=True,
                ):
                    if (
                        not summary["related"]
                        or directory[county][1] not in areas[state, family]
                    ):
                        continue
                    summary.update(
                        schedule="AVERA" + state + family,
                        carrier="Avera Health Plans",
                        networkName=family,
                        issuerNetwork=True,
                        date=month,
                        index=url,
                        source=link,
                    )
                    yield county, summary, groups
                    count += 1
            print(family, count, flush=True)
            if not count:
                raise ValueError("No Avera prices for " + family)

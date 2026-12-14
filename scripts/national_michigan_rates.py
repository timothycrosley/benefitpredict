"""Match individual health plans to Michigan issuer and provider network pairs."""

import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import linked_organizations, records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

BASE = "https://bcbsm.sapphiremrfhub.com/"
INDEX = BASE + "tocs/current/blue_cross_blue_shield_of_michigan"
ISSUER = "Blue Cross Blue Shield of Michigan Mutual Insurance Company"
# The issuer index does not specify product IDs. Require a catalog network,
# plan type, individual contract name and provider network on each file.
NETWORKS = {
    "PPO": (
        "15560",
        "PPO - Individual",
        "BCBSMI PPO In Network Rates MRF",
        "BCBSMI_Blue-Cross-Blue-Shield-of-Michigan_in-network-rates",
        "PPO",
        "Blue Cross Premier",
    ),
    "PREFERRED": (
        "98185",
        "HMO - Individual",
        "In Network Rates for Blue Cross HMO (Preferred HMO)",
        "BLUE-CARE-NETWORK_HMO_in-network",
        "BLUE-CARE-NETWORK_HMO",
        "Blue Cross Preferred",
    ),
    "SELECT": (
        "98185",
        "HMO - Select PCP Focus - Individual",
        "In Network Rates for Blue Cross Select HMO (PCP Focus)",
        "BLUE-CARE-NETWORK_PCP-Focus-Select-HMO_in-network",
        "BLUE-CARE-NETWORK_PCP-Focus-Select-HMO",
        "Blue Cross Select",
    ),
    "LOCAL": (
        "98185",
        "HMO - Local - Individual",
        "In Network Rates for Blue Cross Local HMO",
        "BLUE-CARE-NETWORK_Local-HMO_in-network",
        "BLUE-CARE-NETWORK_Local-HMO",
        "Blue Cross Local HMO",
    ),
}


def schedules(index):
    if index["reporting_entity_name"] != "Blue Cross Blue Shield of Michigan":
        raise ValueError("Unexpected Michigan exchange issuer")
    month = date.fromisoformat(index["last_updated_on"]).strftime("%Y%m")
    for tag, (issuer, name, desc, family, _, _) in NETWORKS.items():
        links = set()
        for row in index["reporting_structure"]:
            if not any(
                p["plan_market_type"] == "Individual"
                and p["plan_id_type"] == "HIOS"
                and p["plan_id"] == issuer
                and p.get("issuer_name") == ISSUER
                and p["plan_name"] == name
                for p in row["reporting_plans"]
            ):
                continue
            for f in row["in_network_files"]:
                if f["description"] != desc:
                    continue
                url = f["location"]
                if not re.fullmatch(
                    re.escape(BASE + "mrfs/" + month + "/")
                    + r"\d{4}-\d\d-\d\d_"
                    + re.escape(family)
                    + r"\.json\.gz",
                    url,
                ):
                    raise ValueError("Unexpected Michigan network URL")
                links.add(url)
        if len(links) != 1:
            raise ValueError("Ambiguous medical file " + tag)
        yield tag, links.pop()


def michigan_rates(cache, download, site, month):
    root = cache / "blues"
    root.mkdir(exist_ok=True, parents=True)
    path = root / "MI-index"
    if download:
        download_mrf(INDEX, path, force=True)
    index = json.loads(path.read_bytes())
    day = date.fromisoformat(index["last_updated_on"])
    if not -31 <= (date.fromisoformat(month) - day).days <= 62:
        raise ValueError("Review Michigan index date")
    for tag, link in schedules(index):
        issuer, name, _, _, header, network = NETWORKS[tag]
        ids = {
            p["id"]
            for file in (site / "data/MI").glob("*.json")
            for p in json.loads(file.read_bytes())["plans"]
            if p["id"].startswith(issuer + "MI")
            and p["network"] == network
            and p["type"] == name[:3]
        }
        raw = root / link.split("/")[-1]
        if download:
            download_mrf(link, raw)
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            stats = run_rust_ingest(
                raw,
                folder,
                codes=[c for c in CODES if c.isdigit()],
                expected_network=header,
                filter_network=True,
            )
            if (
                stats["reporting_entity_name"] != "BCBSMI"
                or not stats["provider_rows"]
                or abs((day - date.fromisoformat(stats["last_updated_on"])).days) > 45
            ):
                raise ValueError("Review Michigan file " + link)
            linked_organizations(folder, cache, retain_groups=True)
            n = 0
            for fee in [False, True]:
                for county, summary, groups in records(
                    folder,
                    cache,
                    "MI",
                    ids,
                    site,
                    required_network=network,
                    urgent=True,
                    universal=True,
                    fee_schedule=fee,
                ):
                    if not summary["related"]:
                        continue
                    summary.update(
                        schedule="BCBSMI" + tag,
                        carrier=network + (" · Fee schedule" if fee else ""),
                        networkName=header,
                        index=INDEX,
                        source=link,
                        date=stats["last_updated_on"],
                        issuerNetwork=True,
                        registryFallback=True,
                        feeSchedule=fee,
                    )
                    yield county, summary, groups
                    n += 1
                if n:
                    break
            print(network, n, flush=True)
            if not n:
                raise ValueError("No Michigan matches for " + network)

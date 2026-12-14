"""UPMC exchange products with explicit outpatient facility prices."""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from national_asc import SCOPES
from national_rates import summarize
from national_uhc_rates import facility_contacts, facility_groups, facility_rows

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://content.upmchp.com/publicweb/"
NETWORKS = {
    "Premium": ("16322PA004", "IND PPO Premium ", "Premium Network"),
    "Partner": ("16322PA005", "IND EPO Partner ", "UPMC Partner Network"),
    "Select": ("16322PA005", "IND EPO Select ", "UPMC Select Network"),
}


def matched_files(index, month):
    if index["reporting_entity_name"] != "UPMC Health Plan":
        raise ValueError("Review UPMC index issuer")
    linked = defaultdict(set)
    for row in index["reporting_structure"]:
        for p in row["reporting_plans"]:
            if (
                p["issuer_name"] != "UPMC Health Options"
                or p["plan_market_type"] != "individual"
                or p["plan_id_type"] != "HIOS"
            ):
                continue
            for label, (product, _, _) in NETWORKS.items():
                if re.fullmatch(product + r"\d{4}", p["plan_id"]) and p[
                    "plan_name"
                ].endswith(" - " + label + " Network"):
                    (file,) = row["in_network_files"]
                    url = file["location"]
                    if not re.fullmatch(
                        re.escape(ROOT + month)
                        + r"/in-network-rates/\d+-in-network-rates\.json",
                        url,
                    ):
                        raise ValueError("Review UPMC source")
                    linked[label, url].add(p["plan_id"])
    if sorted(label for label, _ in linked) != sorted(NETWORKS) or len(
        set.union(*linked.values())
    ) != sum(map(len, linked.values())):
        raise ValueError("Missing or ambiguous UPMC product network")
    return linked


def upmc_rates(cache, download, site, month):
    root = cache / "upmc" / month
    root.mkdir(exist_ok=True, parents=True)
    url = ROOT + "table-of-contents/" + month + "_UPMC-Health-Plan_index.json"
    index = root / "up.index"
    if download:
        download_mrf(url, index)
    data = json.loads(index.read_bytes())
    day = data["last_updated_on"][:10]
    if not 0 <= (date.fromisoformat(month) - date.fromisoformat(day)).days <= 45:
        raise ValueError("Stale UPMC file")
    directory = json.loads((site / "data/PA.json").read_bytes())
    contacts = facility_contacts(cache)
    for (label, link), ids in matched_files(data, month).items():
        _, prefix, header = NETWORKS[label]
        path = root / link.split("/")[-1]
        if download:
            download_mrf(link, path)
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            stats = run_rust_ingest(
                path,
                folder,
                codes=list(SCOPES),
                expected_network=header,
                filter_network=True,
                outpatient_only=True,
            )
            if (
                stats["last_updated_on"] != day
                or stats["reporting_entity_name"] != "UPMC Health Plan"
                or not stats["provider_rows"]
            ):
                raise ValueError("Review UPMC file " + link)
            count = 0
            for county, prices in facility_rows(folder, cache, "PA").items():
                if county not in directory:
                    continue
                catalog = site / "data/PA" / (directory[county][2] + ".json")
                plans = json.loads(catalog.read_bytes())["plans"]
                matched = sorted(
                    {
                        p["id"]
                        for p in plans
                        if p["id"] in ids
                        and p["network"].startswith(prefix)
                        and p["issuer"] == "UPMC Health Options, Inc."
                    }
                )
                if not matched:
                    continue
                summary = summarize(prices)
                yield (
                    county,
                    {
                        "schedule": "UPMC" + label.upper(),
                        "carrier": "UPMC "
                        + label
                        + " · Endoscopy facility charges only",
                        "date": day,
                        "index": url,
                        "source": link,
                        "plans": matched,
                        "networkName": header,
                        "organizationNpi": True,
                        "facilityOnly": True,
                        "outpatientVerified": True,
                        "prices": summary,
                        "related": summary,
                    },
                    facility_groups(prices, county, contacts),
                )
                count += 1
            print("UPMC", label, count, flush=True)

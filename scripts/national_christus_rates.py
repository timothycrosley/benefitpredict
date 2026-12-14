"""CHRISTUS individual exchange networks in Louisiana and Texas."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from national_moda import linked_organizations, records
from national_rates import CODES
from national_sparq_rates import publication

from benefitpredict.warehouse import download_mrf, run_rust_ingest

DIRECTORY = "https://chppayment.christushealth.org/documents/ATEX/"
NETWORKS = {
    "TX": ("66252TX038", "CHRISTUS Health Plan Texas"),
    "LA": ("98780LA022", "CHRISTUS Health Plan Louisiana"),
}


def archives(html, month):
    found = {}
    for day, state in re.findall(
        r'(?i:href)="/documents/ATEX/(\d{4}-\d\d-\d\d)_chp_(la|tx)-hix_in-network-rates\.json"',
        html,
    ):
        publication(day, month)
        if state.upper() in found:
            raise ValueError("Ambiguous CHRISTUS exchange publication")
        found[state.upper()] = day
    if found.keys() != NETWORKS.keys():
        raise ValueError("Missing CHRISTUS exchange publication")
    return found


def check_header(header, day, state):
    # Both states use the claim payer ID in the plan ID field. Never use
    # 52106 as a HIOS match. Require the state exchange label instead.
    expected = {
        "reporting_entity_name": "christus health plan",
        "reporting_entity_type": "health insurance issuer",
        "plan_name": f"CHP {state} HIX",
        "plan_id_type": "HIOS",
        "plan_id": "52106",
        "plan_market_type": "individual",
        "last_updated_on": day,
        "version": "v1.0.0",
    }
    if any(header.get(k) != v for k, v in expected.items()):
        raise ValueError("Review CHRISTUS exchange file header")


def eligible(plans, state):
    product, network = NETWORKS[state]
    local = [p for p in plans if p["issuer"] == "CHRISTUS Health Plan"]
    if not local or any(
        p["id"][:10] != product or p["type"] != "HMO" or p["network"] != network
        for p in local
    ):
        raise ValueError("Review CHRISTUS network or product change")
    return {p["id"] for p in local}


def christus_rates(cache, download, site, month):
    root = cache / "christus"
    root.mkdir(parents=True, exist_ok=True)
    index = root / "index"
    if download:
        download_mrf(DIRECTORY, index, force=True)
    for state, day in archives(index.read_text(), month).items():
        network = NETWORKS[state][1]
        ids = eligible(
            (
                p
                for f in (site / "data" / state).glob("*.json")
                for p in json.loads(f.read_bytes())["plans"]
            ),
            state,
        )
        source = root / f"{day}_chp_{state.lower()}-hix_in-network-rates.json"
        url = DIRECTORY + source.name
        if download:
            download_mrf(url, source)
        with source.open("rb") as stream:
            head = stream.read(16384).split(b'"provider_references"', 1)[0]
        check_header(json.loads(head.rstrip().removesuffix(b",") + b"}"), day, state)
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            # Legacy v1.0.0 uses service_code for place of service. records()
            # requires specific office, lab or outpatient procedure codes.
            stats = run_rust_ingest(source, folder, codes=list(CODES))
            if (
                stats["reporting_entity_name"] != "christus health plan"
                or stats["last_updated_on"] != day
            ):
                raise ValueError("Review CHRISTUS rate publication")
            linked_organizations(folder, cache)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                state,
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
                    schedule="CHP" + state,
                    carrier="CHRISTUS · " + state + " exchange",
                    date=day,
                    index=DIRECTORY,
                    source=url,
                    issuerNetwork=True,
                    organizationNpi=True,
                    stateExchange=True,
                    networkName=f"CHP {state} HIX",
                )
                yield county, summary, groups
                count += 1
            if not count:
                raise ValueError("No CHRISTUS network matches for " + state)
            print("CHRISTUS", state, count, "county schedules", flush=True)

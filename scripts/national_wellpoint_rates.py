"""Wellpoint individual medical networks. Washington uses its own calculator."""

import gzip
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from national_moda import linked_clinicians, records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/wellpoint/"
# Medical filenames from Wellpoint's own monthly index, not Anthem's catalog.
MARKETS = {
    "TX": ("47501", "WellPoint", "Wellpoint Texas Essential", "JBLXMED0001"),
    "FL": ("44228", "Wellpoint", "Wellpoint Florida Essential", "JBMEMED0001"),
    "MD": ("72545", "Wellpoint Maryland", "Wellpoint Essential", "JBLTMED0001"),
}


def medical_file(state):
    return ROOT + state + "_" + MARKETS[state][3] + ".json.gz"


def plan_match(plan, state):
    prefix, issuer, medical, _ = MARKETS[state]
    return (
        plan["issuer"] == issuer
        and plan["type"] in ({"POS", "HMO"} if state == "TX" else {"HMO"})
        and re.fullmatch(prefix + state + r"\d{7}", plan["id"]) is not None
        and re.split(",| and ", plan["network"])[0] == medical
    )


def matched_ids(index, month):
    if (
        index["reporting_entity_name"] != "Wellpoint"
        or index["last_updated_on"] != month
    ):
        raise ValueError("Review Wellpoint index issuer or date")
    # Florida also links a separate ACCESS NETWORK schedule (medsurg).
    # None of those provider references establish a state HIX match.
    ignored = {
        ROOT + month + "_wellpoint-" + kind + "_in-network-rates.json.gz"
        for kind in ("vision", "dental", "medsurg")
    }
    ids = {state: set() for state in MARKETS}
    for row in index["reporting_structure"]:
        files = {entry["location"] for entry in row["in_network_files"]} - ignored
        for plan in row["reporting_plans"]:
            pid = plan["plan_id"]
            state = pid[5:7]
            if (
                state not in MARKETS
                or plan["plan_market_type"] != "individual"
                or plan["plan_id_type"] != "HIOS"
            ):
                continue
            if (
                plan["issuer_name"] != "Wellpoint"
                or not re.fullmatch(MARKETS[state][0] + state + r"\d{7}", pid)
                or not plan["plan_name"].startswith(
                    f"Wellpoint {state} Essential-INDIV-"
                )
                or files != {medical_file(state)}
            ):
                raise ValueError("Review Wellpoint medical network for " + pid)
            ids[state].add(pid)
    return ids


def wellpoint_rates(cache, download, site, month):
    root = cache / "wellpoint" / month
    root.mkdir(parents=True, exist_ok=True)

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        return path

    index = ROOT + month + "_wellpoint_index.json.gz"
    with gzip.open(fetch(index)) as src:
        ids = matched_ids(json.load(src), month)
    for state in MARKETS:
        directory = site / "data" / (state + "27")
        supplement = directory.is_dir()
        if not supplement:
            directory = site / "data" / state
        local = {
            p["id"]
            for f in directory.glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["id"] in ids[state] and plan_match(p, state)
        }
        if not local:
            raise ValueError("Review Wellpoint plans in " + state)
        source = medical_file(state)
        header = state + " HIX Individual Network"
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            stats = run_rust_ingest(
                fetch(source),
                folder,
                codes=list(CODES),
                expected_network=header,
                filter_network=True,
                outpatient_only=True,
            )
            if (
                stats["reporting_entity_name"] != "Wellpoint"
                or stats["last_updated_on"] != month
                or not stats["provider_rows"]
            ):
                raise ValueError(source)
            with duckdb.connect(config={"threads": 2, "memory_limit": "2GB"}) as db:
                linked_clinicians(db, folder, cache, "wellpoint-clinicians.parquet")
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                state,
                local,
                site,
                urgent=True,
                supplement=supplement,
                fee_schedule=True,
                unique_only=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="WPE" + state,
                    carrier="Wellpoint · Fee schedule",
                    date=month,
                    index=index,
                    source=source,
                    networkName=header,
                    organizationNpi=True,
                    individualNpi=True,
                    feeSchedule=True,
                )
                yield county, summary, groups
                count += 1
            if not count:
                raise ValueError("No usable Wellpoint schedules in " + state)
            print(
                "Wellpoint", state, len(local), "plans", count, "counties", flush=True
            )

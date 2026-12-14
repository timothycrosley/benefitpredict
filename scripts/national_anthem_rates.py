"""Anthem publishes multiple networks per plan and per provider reference."""

import gzip
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from national_hmhs import merge
from national_moda import linked_clinicians, records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/"
# File, reporting state, issuer HIOS, plan type, catalog medical network,
# provider reference network. Ignore separate dental and pharmacy labels.
MARKETS = {
    "OH_PATHWAY": ("Ohio", "29276", "HMO", "Pathway X HMO", "Pathway HMO"),
    "MO_PATHWAY": ("Missouri", "32753", "EPO", "Pathway", "Pathway"),
    "MO_JBMSMED0001": (
        "Missouri",
        "32753",
        "EPO",
        "Pathway Essentials",
        "MO Pathways Essential",
    ),
    "CT_HXAGMED0000": (
        "Connecticut",
        "86545",
        "PPO",
        "Pathway",
        "CT - HIX/Pathway PPO Individual",
    ),
    "CT_HXBZMED0000": (
        "Connecticut",
        "86545",
        "HMO",
        "Pathway Enhanced",
        "CT - HIX/Pathway HMO Individual",
    ),
    "CO_HXACMED0000": ("Colorado", "76680", "HMO", "Pathway", "CO HMO PATHWAY NON-HPN"),
    "CO_HXJQMED0000": (
        "Colorado",
        "76680",
        "HMO",
        "Mountain Enhanced",
        "CO HMO MOUNTAIN ENHANCED",
    ),
    "GA_HXAHMED0001": (
        "Georgia",
        "49046",
        "HMO",
        "Pathway",
        "EXCHANGES SPC HOSPITAL ANCILLARY  ON INDIVIDUAL",
    ),
    "GA_JBNKMED0001": (
        "Georgia",
        "45334",
        "HMO",
        "Blue Value Individual Network HMO",
        "GA Blue Value HIX Individual Network",
    ),
    "IN_JBGLMED0001": (
        "Indiana",
        "17575",
        "HMO",
        "Anthem Essential",
        "IN Pathways Essential-WGS Only",
    ),
    "ME_HYWWMED0000": (
        "Maine",
        "48396",
        "PPO",
        "Blue Choice PPO",
        "ME - Blue Choice PPO (HIX only)",
    ),
    "WI_HYWJMED0000": ("Wisconsin", "79475", "HMO", "Pathway", "PathWays"),
    "NY_HYPAMED0000": (
        "New York",
        "41046",
        "HMO",
        "Individual Network",
        "INDIVIDUAL NETWORK 2020 pricing",
    ),
    "NH_HXABMED0000": (
        "New Hampshire",
        "96751",
        "HMO",
        "Pathway X Enhanced",
        "NH - HIX Individual On Exchange",
    ),
    "KY_HYLRMED0000": ("Kentucky", "36239", "HMO", "Pathway HMO", "Pathway HMO"),
}


def individual_entries(path, month):
    # The expanded index is too large for memory. Each structure occupies one
    # line. Fail on layout changes instead of silently reading group contracts.
    with gzip.open(path) as data:
        header = b"".join(next(data) for _ in range(5))
        meta = json.loads(header + b"]}")
        if (
            meta["reporting_entity_name"] != "Anthem Inc"
            or meta["last_updated_on"] != month
        ):
            raise ValueError("Anthem index date or issuer changed")
        for line in data:
            if b'"plan_market_type":"individual"' in line:
                yield json.loads(line.rstrip(b",\r\n"))


def matched_ids(entries):
    ids = defaultdict(set)
    for entry in entries:
        # In Ohio the individual index lists the exchange design and the
        # provider network separately. Both must reference the same exact
        # plan in this entry. Tiered hospital and traditional PPO labels do
        # not establish a professional HMO price.
        ohio = defaultdict(set)
        files = {
            f["location"]
            for f in entry["in_network_files"]
            if f["description"] == "In-Network Negotiated Rates Files"
        }
        for p in entry["reporting_plans"]:
            if (
                p.get("issuer_name") != "Anthem Inc"
                or p.get("plan_market_type") != "individual"
                or p.get("plan_id_type") != "HIOS"
            ):
                continue
            for code, (_, prefix, *_) in MARKETS.items():
                if (
                    re.fullmatch(prefix + code[:2] + r"\d{7}", p["plan_id"])
                    and (
                        not code.startswith("MO_")
                        or p.get("plan_name")
                        == MARKETS[code][3].upper() + " - INDIV - ANTHEM"
                    )
                    and set(links(code)) <= files
                ):
                    if code == "OH_PATHWAY":
                        ohio[p["plan_id"]].add(p.get("plan_name"))
                        continue
                    ids[code].add(p["plan_id"])
        for pid, names in ohio.items():
            if {
                "PATHWAY X HMO - INDIV - ANTHEM",
                "PATHWAY HMO - INDIV - ANTHEM",
            } <= names:
                ids["OH_PATHWAY"].add(pid)
    return ids


def links(code):
    if code == "OH_PATHWAY":
        return [
            ROOT + "OH_" + name + ".json.gz"
            for name in ("HXKRMED0000", "HYNWMED0000", "HXKQMED0001")
        ]
    # Three separately indexed files include Missouri's exact Pathway
    # references. The two Pathway X files are a different network.
    if code == "MO_PATHWAY":
        return [
            ROOT + "MO_" + name + ".json.gz"
            for name in ("HXVEMED0000", "HYMXMED0000", "HYMXMED0001")
        ]
    parts = ["_01_02", "_02_02"] if code.startswith("NH_") else [""]
    return [ROOT + code + part + ".json.gz" for part in parts]


def plan_match(p, code):
    _, prefix, kind, label, _ = MARKETS[code]
    medical = re.split(",| and ", p["network"])[0]
    if code == "MO_JBMSMED0001" and medical == "Pathway Essentials Dental Prime":
        medical = "Pathway Essentials"
    # New York's DFS catalog embeds the network as a field in the plan name.
    if not medical and code == "NY_HYPAMED0000" and label in p["name"].split(", "):
        medical = label
    return (
        p["id"].startswith(prefix + code[:2]) and p["type"] == kind and medical == label
    )


def segments(code, header):
    # A single Georgia file combines on- and off-exchange references
    # and has different panels for primary care and specialty services.
    if code == "GA_HXAHMED0001":
        return [
            (
                label,
                [
                    c
                    for c, row in CODES.items()
                    if (row[0] == "Primary care") == primary
                ],
            )
            for label, primary in [
                ("EXCHANGES PCP  ON INDIVIDUAL", True),
                (header, False),
            ]
        ]
    return [(header, list(CODES))]


def anthem_rates(cache, download, site, month):
    root = cache / "anthem" / month
    root.mkdir(exist_ok=True, parents=True)

    def fetch(url):
        path = root / url.split("/")[-1]
        if download:
            download_mrf(url, path)
        return path

    url = ROOT + month + "_anthem_index.json.gz"
    ids = matched_ids(individual_entries(fetch(url), month))
    if not ids:
        raise ValueError("No Anthem files linked")
    for code, (state_name, _, _, _, header) in MARKETS.items():
        entity = (
            "Empire BlueCross BlueShield"
            if state_name == "New York"
            else "Anthem Blue Cross and Blue Shield " + state_name
        )
        state = code[:2]
        directory = site / "data" / (state + "27")
        supplement = directory.is_dir()
        if not supplement:
            directory = site / "data" / state
        local = {
            p["id"]
            for f in directory.glob("*.json")
            for p in json.loads(f.read_bytes())["plans"]
            if p["id"] in ids[code] and plan_match(p, code)
        }
        if not local:
            print("No confirmed Anthem plans", code, flush=True)
            continue
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work)
            files = links(code)
            tasks = [
                (link, name, codes)
                for link in files
                for name, codes in segments(code, header)
            ]
            for i, (link, name, codes) in enumerate(tasks):
                part = folder if len(tasks) == 1 else folder / str(i)
                stats = run_rust_ingest(
                    fetch(link),
                    part,
                    codes=codes,
                    expected_network=name,
                    filter_network=True,
                )
                if (
                    stats["reporting_entity_name"] != entity
                    or stats["last_updated_on"] != month
                    or not stats["provider_rows"]
                ):
                    raise ValueError(link)
                with duckdb.connect(config={"threads": 4, "memory_limit": "4GB"}) as db:
                    linked_clinicians(db, part, cache, "anthem-clinicians.parquet")
            if len(tasks) > 1:
                merge(folder)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                state,
                local,
                site,
                supplement=supplement,
                fee_schedule=True,
                # The split Georgia feed assigns office visits to the PCP
                # segment. It does not establish a single urgent care rate.
                urgent=len(tasks) == len(files),
                unique_only=code.startswith("MO_") or code == "OH_PATHWAY",
                unique_clinicians=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="ANT" + code.replace("_", ""),
                    date=month,
                    networkName=header,
                    carrier="Anthem · Fee schedule · Group prices use medians",
                    index=url,
                    feeSchedule=True,
                    organizationNpi=True,
                    individualNpi=True,
                    parts=len(files),
                )
                if len(tasks) > len(files):
                    summary["primaryNetwork"] = tasks[0][1]
                if code == "OH_PATHWAY":
                    summary["carrier"] = "Anthem · Pathway HMO · Fee schedule"
                if len(files) == 1:
                    summary["source"] = files[0]
                yield county, summary, groups
                count += 1
            print(code, count, flush=True)

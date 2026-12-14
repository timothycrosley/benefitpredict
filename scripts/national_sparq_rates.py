"""Individual market hospital and clinician files published via HealthSparq."""

import gzip
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import duckdb
from national_moda import records
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

NE = "https://mrf.healthsparq.com/bcbsne-egress.nophi.kyruushsq.com/prd/mrf/BCBSNE_I/BCBSNE/"
MVP = "https://mrf.healthsparq.com/mvp-egress.nophi.kyruushsq.com/prd/mrf/MVP_I/MVP/"
NETWORKS = {
    "NetworkBlue": "NEtwork BLUE",
    "BlueprintHealth": "Blueprint Health",
    "PremierSelectBlueChoice": "Premier Select BlueChoice",
}


def publication(day, month):
    # Both issuers have published January files during December.
    gap = (date.fromisoformat(day) - date.fromisoformat(month)).days
    if not -62 <= gap <= 31:
        raise ValueError("Check HealthSparq publication date")


def individual(meta, month, entity, schema):
    for row in meta["files"]:
        if row["fileSchema"] != schema or row["reportingEntityName"] != entity:
            continue
        for plan in row["reportingPlans"]:
            if plan["planIdType"] != "hios" or plan["planMarketType"] != "individual":
                continue
            day = row["lastUpdatedOn"]
            publication(day, month)
            part = (
                "tableOfContents" if schema == "TABLE_OF_CONTENTS" else "inNetworkRates"
            )
            filename = row["fileName"]
            if row["filePath"] != f"{day}/{part}/{filename}" or not filename.startswith(
                day + "_"
            ):
                raise ValueError("HealthSparq path changed")
            yield plan, day, row["filePath"]


def ne_indexes(meta, month):
    indexes = {}
    for p, day, path in individual(meta, month, "BCBSNE", "TABLE_OF_CONTENTS"):
        name = p["planName"]
        if p["planId"] != "29678" or name not in {s.upper() for s in NETWORKS.values()}:
            continue
        if (
            not path.endswith(f"/{day}_29678{name.replace(' ', '-')}_index.json.gz")
            or name in indexes
        ):
            raise ValueError(name)
        indexes[name] = (day, NE + path)
    if len(indexes) != len(NETWORKS):
        raise ValueError("Missing Nebraska network")
    return indexes


def ne_file(toc, name, day):
    if toc["reporting_entity_name"] != "BCBSNE" or toc["last_updated_on"] != day:
        raise ValueError("Check Nebraska issuer and date")
    sources = set()
    for entry in toc["reporting_structure"]:
        if not any(
            p["issuer_name"] == "BCBSNE"
            and p["plan_id_type"] == "hios"
            and p["plan_id"] == "29678"
            and p["plan_market_type"] == "individual"
            and p["plan_name"] == name
            for p in entry["reporting_plans"]
        ):
            continue
        for f in entry["in_network_files"]:
            url = f["location"]
            if name == "NETWORK BLUE":
                # The nationwide BlueCard list also appears in the two local
                # indexes. Never use it for those narrower medical networks.
                if f[
                    "description"
                ] == "Nebraska, Blue Cross and Blue Shield" and re.fullmatch(
                    r"https://bcbsne\.mrf\.bcbs\.com/\d{4}-\d\d_260_34P0_in-network-rates\.json\.gz",
                    url.split("?")[0],
                ):
                    sources.add(url)
            elif (
                url
                == NE
                + f"{day}/inNetworkRates/{day}_{name.replace(' ', '')}_BCBSNE.json.gz"
            ):
                sources.add(url)
    if len(sources) != 1:
        raise ValueError("Check Nebraska rate file " + name)
    return sources.pop()


def fetch(folder, url, download, force=False):
    path = folder / Path(urlsplit(url).path).name
    if download:
        download_mrf(url, path, force=force)
    return path


def ne_rates(cache, download, site, month):
    root = cache / "bcbsne"
    root.mkdir(parents=True, exist_ok=True)
    meta = json.loads(
        fetch(root, NE + "latest_metadata.json", download, True).read_bytes()
    )
    indexes = ne_indexes(meta, month)
    for header, network in NETWORKS.items():
        day, index = indexes[network.upper()]
        with gzip.open(fetch(root, index, download, True)) as f:
            source = ne_file(json.load(f), network.upper(), day)
        ids = {
            p["id"]
            for path in (site / "data/NE").glob("*.json")
            for p in json.loads(path.read_bytes())["plans"]
            if p["id"].startswith("29678NE")
            and p["issuer"] == "Blue Cross and Blue Shield of Nebraska"
            and p["network"] == network
        }
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            stats = run_rust_ingest(
                fetch(root, source, download),
                folder,
                codes=list(CODES),
                expected_network=header,
            )
            entity = (
                "BLUE CROSS AND BLUE SHIELD OF NEBRASKA"
                if header == "NetworkBlue"
                else "BCBSNE"
            )
            if stats["reporting_entity_name"] != entity or not stats["provider_rows"]:
                raise ValueError(header)
            publication(stats["last_updated_on"], month)
            count = 0
            for county, summary, groups in records(
                folder,
                cache,
                "NE",
                ids,
                site,
                required_network=network,
                universal=True,
                fee_schedule=True,
            ):
                if not summary["related"]:
                    continue
                summary.update(
                    schedule="BCBSNE" + header,
                    carrier="Blue Cross Nebraska · Fee schedule",
                    issuerNetwork=True,
                    feeSchedule=True,
                    networkName=header,
                    date=stats["last_updated_on"],
                    index=index,
                )
                yield county, summary, groups
                count += 1
            if not count:
                raise ValueError("No matched prices for " + network)
            print("BCBSNE", network, count, flush=True)


def mvp_files(meta, month):
    result = {}
    for plan, day, path in individual(
        meta, month, "MVP Health Care, Inc", "IN_NETWORK_RATES"
    ):
        pid = plan["planId"]
        if not re.fullmatch(r"(56184NY|77566VT)\d{7}", pid):
            continue
        if (
            not path.endswith(f"/{day}_{pid}_MVP-Health-Care,-Inc.json.gz")
            or pid in result
        ):
            raise ValueError("Unexpected MVP plan schedule " + pid)
        result[pid] = (day, MVP + path)
    return result


def mvp_providers(folder, cache):
    # The payer often supplies a tax identifier for the practice. Only name
    # a clinician if the *entire* reference identifies one NPI. Never print a TIN.
    path = folder / "providers.parquet"
    tmp = folder / "identified.parquet"
    duckdb.execute(
        """
        COPY (WITH providers AS (SELECT *,count(*) OVER(PARTITION BY provider_group_id) n FROM read_parquet(?))
        SELECT p.* EXCLUDE(n) REPLACE(coalesce(o.legal,c.display || ' · NPI ' || p.npi) AS business_name)
        FROM providers p LEFT JOIN read_parquet(?) o USING(npi)
        LEFT JOIN read_parquet(?) c USING(npi)
        WHERE n=1 AND (length(o.legal)>2 OR c.display IS NOT NULL))
        TO ? (FORMAT PARQUET)
    """,
        [
            str(path),
            str(cache / "organizations.parquet"),
            str(cache / "mvp-clinicians.parquet"),
            str(tmp),
        ],
    )
    tmp.replace(path)


def mvp_rates(cache, download, site, month):
    root = cache / "mvp"
    root.mkdir(exist_ok=True, parents=True)
    index = MVP + "latest_metadata.json"
    files = mvp_files(
        json.loads(fetch(root, index, download, True).read_bytes()), month
    )
    for state in ("NY", "VT"):
        # The Vermont 2027 catalog uses local IDs. Match only HIOS IDs present
        # in the original exchange catalogs and never infer a match from a name.
        ids = {
            p["id"]
            for path in (site / "data" / state).glob("*.json")
            for p in json.loads(path.read_bytes())["plans"]
            if p["issuer"] == "MVP Health Plan, Inc."
        }
        if not ids & files.keys():
            raise ValueError("No MVP files for " + state)
        schedules = {}
        for pid in sorted(ids & files.keys()):
            day, source = files[pid]
            with TemporaryDirectory(dir=root) as tmp:
                folder = Path(tmp)
                stats = run_rust_ingest(
                    fetch(root, source, download), folder, codes=list(CODES)
                )
                if (
                    stats["reporting_entity_name"] != "MVP Health Care, Inc"
                    or stats["last_updated_on"] != day
                    or not stats["provider_rows"]
                ):
                    raise ValueError(source)
                mvp_providers(folder, cache)
                for county, summary, groups in records(
                    folder,
                    cache,
                    state,
                    {pid},
                    site,
                    unique_only=True,
                    fee_fallback=True,
                    urgent=True,
                ):
                    if not summary["related"]:
                        continue
                    # Verify equality at the county level before sharing storage.
                    # Preserve every linked ID even if the plan files were duplicates.
                    key = (
                        county,
                        day,
                        json.dumps(
                            [
                                summary["prices"],
                                summary["related"],
                                summary.get("feeCodes"),
                                groups,
                            ],
                            sort_keys=True,
                        ),
                    )
                    if key in schedules:
                        schedules[key][1]["plans"].append(pid)
                        continue
                    summary.update(
                        schedule="MVP" + pid,
                        carrier="MVP Health Care",
                        index=index,
                        date=day,
                        individualNpi=True,
                    )
                    schedules[key] = (county, summary, groups)
        if not schedules:
            raise ValueError("No verified MVP prices for " + state)
        print("MVP", state, len(schedules), flush=True)
        yield from schedules.values()

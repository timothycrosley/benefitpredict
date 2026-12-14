"""Match Alaska Legacy plans to Premera's Alaska medical network only."""

import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from national_moda import records
from national_rates import CODES

from benefitpredict.carriers.premera import PREMERA_METADATA_URL, PREMERA_MRF_BASE
from benefitpredict.warehouse import download_mrf, run_rust_ingest

NETWORK = "Legacy and Dental Select"


def alaska_file(metadata, month):
    schedules = {}
    for row in metadata["files"]:
        if (
            row["fileSchema"] != "IN_NETWORK_RATES"
            or row.get("reportingEntityName") != "PREMERA BLUE CROSS"
        ):
            continue
        # The same plan also lists Washington rates and a bundle file.
        path = row["filePath"]
        match = re.fullmatch(
            r"(\d{4}-\d\d-\d\d)/inNetworkRates/(\d{4}-\d\d-01)_valpmak-root_[a-f0-9-]{36}_in-network-rates\.json\.zip",
            path,
        )
        if not match:
            continue
        if row["lastUpdatedOn"] != match[1] or row["fileName"] != path.split("/")[-1]:
            raise ValueError("Premera Alaska file metadata changed")
        for p in row["reportingPlans"]:
            if (
                p["planMarketType"] == "individual"
                and p["planIdType"] == "hios"
                and re.fullmatch(r"38344AK\d{7}", p["planId"])
            ):
                schedules.setdefault(path, set()).add(p["planId"])
    if len(schedules) != 1:
        raise ValueError("Missing or ambiguous Alaska medical file")
    path, ids = next(iter(schedules.items()))
    # The December publication lives in a January directory. The actual
    # service file has its own date, checked independently below.
    if abs((date.fromisoformat(path[:10]) - date.fromisoformat(month)).days) > 40:
        raise ValueError("Review Premera publication date")
    return PREMERA_MRF_BASE + path, ids


def premera_rates(cache, download, site, month):
    root = cache / "premera"
    root.mkdir(exist_ok=True, parents=True)
    meta = root / "latest_metadata.json"
    if download:
        download_mrf(PREMERA_METADATA_URL, meta, force=True)
    url, ids = alaska_file(json.loads(meta.read_bytes()), month)
    source = root / url.split("/")[-1]
    if download:
        download_mrf(url, source)
    with ZipFile(source) as z:
        if z.namelist() != [source.stem]:
            raise ValueError("Review Premera archive layout")
    with TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        stats = run_rust_ingest(
            source,
            folder,
            codes=list(CODES),
            expected_network=NETWORK,
            outpatient_only=True,
        )
        day = stats["last_updated_on"]
        if (
            stats["reporting_entity_name"] != "VALPMAK-Root"
            or not source.name.startswith(day[:7] + "-01_")
            or not -30
            <= (date.fromisoformat(month) - date.fromisoformat(day)).days
            <= 90
        ):
            raise ValueError("Review Alaska rate file and date")
        count = 0
        for county, summary, groups in records(
            folder,
            cache,
            "AK",
            ids,
            site,
            required_network=NETWORK,
            universal=True,
            urgent=True,
        ):
            if not summary["related"]:
                continue
            summary.update(
                schedule="PREMERAAK",
                carrier="Premera Blue Cross Alaska",
                networkName=NETWORK,
                date=day,
                index=PREMERA_METADATA_URL,
                source=url,
            )
            yield county, summary, groups
            count += 1
        print("Premera Alaska", count, flush=True)
        if not count:
            raise ValueError("No matched Alaska rates")

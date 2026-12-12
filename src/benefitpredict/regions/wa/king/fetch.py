"""Download every source file and turn insurer rate files into query-ready Parquet.

Files are large (about 8 GB in total) and are kept in the cache, so reruns only fetch what is missing.
Delete a file from ``~/.cache/benefitpredict/raw`` to refresh it. Insurers republish monthly.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import httpx

from benefitpredict.carriers import get_carrier
from benefitpredict.regions.wa.king.druglists import LISTS, list_pdf
from benefitpredict.regions.wa.king.prices import AMBETTER_SELECT
from benefitpredict.regions.wa.king.registry import NPPES_PAGE, build_registry
from benefitpredict.regions.wa.king.services import all_codes
from benefitpredict.warehouse import download_mrf, get_parquet_dir, get_raw_dir, run_rust_ingest

NADAC_SEARCH = "https://data.medicaid.gov/api/1/search?fulltext=NADAC"
COST_PLUS = "https://us-central1-costplusdrugs-publicapi.cloudfunctions.net/main"
ZCTA = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_zcta_national.zip"
UHC_FILES = {"uhc": "Washington-Provider-Network_WANETWORKEXGN", "uhc_anc": "National-Ancillary-Network_NANETWORKEXGN"}

Log = Callable[[str], None]


def _client() -> httpx.Client:
    return httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})


def rate_file_urls() -> dict[str, list[str]]:
    """Current in-network file(s) for each insurer's King County marketplace network."""
    urls: dict[str, list[str]] = {}
    for carrier in ("ambetter", "bridgespan", "chpw", "kaiser", "molina", "premera", "regence", "wellpoint", "lifewise"):
        plans = get_carrier(carrier).list_plans(include_all_files=carrier == "molina")
        if not plans:
            raise RuntimeError(f"{carrier}: no plans found in its price index")
        urls[carrier] = plans[0].mrf_urls if carrier == "molina" else plans[0].mrf_urls[:1]
    index = get_carrier("regence").fetch_index(refresh=True)  # its links are signed and expire
    urls["bluecard"] = sorted({
        f["location"]
        for rs in index["reporting_structure"] if any(p["plan_id"].startswith("87718WA217") for p in rs["reporting_plans"])
        for f in rs.get("in_network_files", []) if "_430_65B0_" in f["location"]
    }, key=_local_name)
    month = dt.date.today().replace(day=1).isoformat()
    for name, network in UHC_FILES.items():
        urls[name] = [f"https://transparency-in-coverage.uhc.com/api/v1/uhc/blobs/download/{month}/{month}_UnitedHealthcare-of-Oregon-Inc-_Insurer_{network}_in-network-rates.json.gz"]
    return urls


def _local_name(url: str) -> str:
    return url.split("?")[0].rsplit("/", 1)[-1]


def _repair_chpw(path: Path) -> Path:
    """CHPW's export elides long provider lists as ``...(69)``, which is not valid JSON."""
    fixed = path.with_name("clean_" + path.name)
    if not fixed.exists():
        fixed.write_bytes(re.sub(rb",?\s*\.\.\.\(\d+\)", b"", path.read_bytes()))
    return fixed


def _merge(parts: list[Path], out: Path) -> None:
    """Combine many small files, keeping their rate-group ids distinct."""
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    for table in ("rates", "rate_providers", "providers"):
        offset = "" if table == "providers" else " REPLACE (rate_group_id + {i} AS rate_group_id)"
        union = " UNION ".join(f"SELECT *{offset.format(i=i * 10_000_000)} FROM '{p}/{table}.parquet'" for i, p in enumerate(parts))
        con.execute(f"COPY ({union}) TO '{out}/{table}.parquet' (FORMAT parquet)")


def split_ambetter(raw: Path) -> None:
    """Ambetter puts two networks in one file and tags each provider group. Give each network its own folder."""
    tags = {g["provider_group_id"]: g["network_name"] for g in json.loads(raw.read_bytes())["provider_references"]}
    both = get_parquet_dir() / "kc_ambetter"
    select = get_parquet_dir() / f"kc_{AMBETTER_SELECT}"
    select.mkdir(exist_ok=True)
    for table in ("rates", "rate_providers"):
        shutil.copy(both / f"{table}.parquet", select / f"{table}.parquet")
    con = duckdb.connect()
    con.execute(f"CREATE TABLE everyone AS SELECT * FROM '{both}/providers.parquet'")
    for folder, tag in ((both, "Exchange WA"), (select, "Washington Cascade Care Select")):
        ids = [i for i, names in tags.items() if tag in names]
        if not ids:
            raise RuntimeError(f"Ambetter's file no longer tags a network {tag!r}")
        con.execute(f"COPY (SELECT * FROM everyone WHERE provider_group_id IN (SELECT unnest(?))) TO '{folder}/providers.parquet' (FORMAT parquet)", [ids])


def fetch_rates(log: Log) -> None:
    codes = all_codes()
    for carrier, urls in rate_file_urls().items():
        folder = get_raw_dir() / carrier.removesuffix("_anc")
        log(f"{carrier}: {len(urls)} file(s)")

        def grab(url: str, folder: Path = folder) -> Path | None:
            try:
                return download_mrf(url, folder / _local_name(url))
            except httpx.HTTPStatusError as err:
                log(f"  skipped {_local_name(url)}: HTTP {err.response.status_code}")
                return None

        with ThreadPoolExecutor(6) as pool:
            files = [f for f in pool.map(grab, urls) if f]
        if not files:
            raise RuntimeError(f"{carrier}: nothing could be downloaded")
        if carrier == "chpw":
            files = [_repair_chpw(f) for f in files]
        target = get_parquet_dir() / f"kc_{carrier}"
        if carrier == "bluecard":  # parts reuse provider ids, so keep them apart
            for i, file in enumerate(files, 1):
                run_rust_ingest(file, get_parquet_dir() / f"kc_bluecard_{i}", codes=codes)
            continue
        if len(files) == 1:
            run_rust_ingest(files[0], target, codes=codes)
            if carrier == "ambetter":
                split_ambetter(files[0])
            continue
        scratch = get_parquet_dir() / "parts" / carrier
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda f: run_rust_ingest(f, scratch / f.stem, codes=codes), files))
        _merge([scratch / f.stem for f in files], target)


def fetch_reference(log: Log) -> dict[str, Path]:
    """Provider registry, drug prices, and ZIP code locations."""
    folder = get_raw_dir() / "reference"
    folder.mkdir(parents=True, exist_ok=True)
    with _client() as client:
        nppes = next(iter((get_raw_dir() / "nppes").glob("*.zip")), None)
        registry = get_parquet_dir() / "registry.parquet"
        if not registry.exists():
            if nppes is None:
                name = re.search(r"NPPES_Data_Dissemination_[A-Z][a-z]+_\d{4}_V2\.zip", client.get(NPPES_PAGE).text)[0]
                log("provider registry (1.1 GB)")
                nppes = download_mrf(f"https://download.cms.gov/nppes/{name}", get_raw_dir() / "nppes" / name)
            log("reading provider registry")
            build_registry(nppes, registry)

        nadac = folder / "nadac.csv"
        if not nadac.exists():
            year = str(dt.date.today().year)
            hits = client.get(NADAC_SEARCH + "%20" + year).json()["results"].values()
            found = next(h for h in hits if "Average Drug Acquisition Cost" in h["title"] and h["title"].endswith(year))
            log("pharmacy cost survey")
            download_mrf(found["distribution"][0]["downloadURL"], nadac)

        cost_plus = folder / "cost_plus.json"
        if not cost_plus.exists():
            cost_plus.write_bytes(client.get(COST_PLUS).raise_for_status().content)

        zips = folder / "zcta.txt"
        if not zips.exists():
            archive = download_mrf(ZCTA, folder / "zcta.zip")
            with zipfile.ZipFile(archive) as zf:
                zips.write_bytes(zf.read(next(n for n in zf.namelist() if n.endswith(".txt"))))
        druglists = get_raw_dir() / "druglists"
        druglists.mkdir(exist_ok=True)
        for name, years in LISTS.items():
            for year, url in years.items():
                if not (pdf := list_pdf(druglists, name, year)).exists():
                    log(f"{name} drug list, {year}")
                    body = client.get(url).raise_for_status().content
                    if not body.startswith(b"%PDF"):
                        raise RuntimeError(f"{url} isn't a PDF any more")
                    pdf.write_bytes(body)
    return {"druglists": druglists, "nadac_csv": nadac, "cost_plus_json": cost_plus, "zcta_txt": zips}

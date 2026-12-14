"""CDPHP professional reference ranges without plan or cost-sharing attribution."""

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from national_places import US, save
from national_rates import CODES

from benefitpredict.warehouse import download_mrf, run_rust_ingest

ROOT = "https://cdphp-s3-us-e-p-pricing.s3.amazonaws.com/data/"


def references(folder, cache, site, day, url):
    # Keep taxonomy matches for the exact organization NPI on the price.
    # CDPHP's v1.1.0 archive links provider groups to individual fee schedules
    # but gives neither HIOS plan numbers nor an exchange network label.
    rows = duckdb.execute(
        """
      SELECT county,legal,city,postal,billing_code,specialty,
             round(min(negotiated_rate)*100)::int,round(max(negotiated_rate)*100)::int
      FROM read_parquet(?) r JOIN read_parquet(?) l USING(rate_group_id)
      JOIN read_parquet(?) p USING(provider_group_id)
      JOIN read_parquet(?) n USING(npi) JOIN read_parquet(?) o USING(npi)
      JOIN read_parquet(?) s USING(npi)
      WHERE state='NY' AND billing_code_type='CPT' AND billing_class='Professional'
        AND negotiated_type='fee schedule' AND modifiers='' AND length(trim(legal))>2
        AND service_codes='11' AND negotiated_rate BETWEEN 1 AND 10000
      GROUP BY ALL ORDER BY 1,2,3,4,5
    """,
        [
            str(folder / (name + ".parquet"))
            for name in ("rates", "rate_providers", "providers")
        ]
        + [
            str(cache / name)
            for name in (
                "npi.parquet",
                "organizations.parquet",
                "specialties-v2.parquet",
            )
        ],
    ).fetchall()
    result = {}
    names = defaultdict(dict)
    for county, name, city, z, code, specialty, low, high in rows:
        service, label, *key = CODES[code]
        if service in (
            "Medical equipment",
            "Outpatient surgery professional fee",
        ) or specialty != (key[0] if key else service):
            continue
        if county not in result:
            catalog = site / "data/NY27" / f"{county}.json"
            if not catalog.exists() or not any(
                p["issuer"] == "CDPHP"
                for p in json.loads(catalog.read_bytes())["plans"]
            ):
                continue
            result[county] = {"kind": "office", "providers": [], "services": {}}
        data = result[county]
        identity = (name, city, z)
        if identity not in names[county]:
            names[county][identity] = len(data["providers"])
            data["providers"].append(
                {"name": name, "address": city + " · " + z, "updated": day, "url": url}
            )
        data["services"].setdefault(label, []).append(
            [names[county][identity], "professional", "CDPHP fee schedule", low, high]
        )
    if not result:
        raise ValueError("Missing CDPHP office prices")
    return result


def build(cache, month, download, site=US):
    root = cache / "cdphp"
    source = root / (month + "_CDPHP_in-network-rate.zip")
    url = ROOT + source.name
    if download:
        download_mrf(url, source)
    with TemporaryDirectory(dir=root) as work:
        folder = Path(work)
        stats = run_rust_ingest(source, folder, codes=list(CODES))
        day = stats["last_updated_on"]
        if (
            stats["reporting_entity_name"] != "CDPHP"
            or not 0 <= (date.fromisoformat(month) - date.fromisoformat(day)).days <= 62
        ):
            raise ValueError("Check CDPHP issuer and rate file date")
        data = references(folder, cache, site, day, url)
        save(site / "prices/references/CDPHP.json", data)
        print("CDPHP county references", len(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("--month", default=date.today().replace(day=1).isoformat())
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    build(args.cache, args.month, args.download)

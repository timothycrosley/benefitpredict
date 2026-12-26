"""Re-read source evidence before attributing a billing setting to any aggregate."""

import csv
import json
import re
import subprocess
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_product import REVIEWS
from scripts.national_batch import OUT
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

BIN = ROOT / "cache/national-coverage/cargo/release/benefitpredict-ingest"
WELLPOINT = {
    "560bf1d4934cd377c4fee75513571c5f6077b77b875f931d72d50254afcd747b",
    "dfc1e78d4cb56147cc89fa7effea80d5ef865128cc9bf489f11515c2f7429d7d",
}


def inputs():
    with Path("build/pricecheck19/sources.csv").open() as f:
        for row in csv.DictReader(f):
            d, url = row["sha256"], row["source_without_query"]
            if not (
                d in WELLPOINT
                or d in {r.digest for r in REVIEWS.values()}
                or re.search(r"_(?:[A-Z]{2})NETWORKEXGN_in-network-rates.json.gz$", url)
                and "Amwell" not in url
            ):
                continue
            if not (OUT / d / "meta.json").is_file():
                continue
            for folder in ("archive", "raw/marketplace-dec19", "raw/marketplace-dec18"):
                path = ROOT / folder / "blobs" / d[:2]
                source = next(path.glob(d + ".*"), None)
                if source:
                    yield d, url, source
                    break
            else:
                raise ValueError("Missing retained file " + d)


def expiry_groups(db, rates):
    """Count only explicit finite dates in the range. A sentinel gives no end date."""
    result = db.execute(
        """with parsed as (
           select setting,billing_class,negotiation_arrangement,
             case when regexp_full_match(expiration_date,
                   '[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}/[0-9]{2}/[0-9]{4}')
               then try_strptime(expiration_date,['%Y-%m-%d','%m/%d/%Y'])::date end as expiry
           from read_parquet(?))
        select setting,billing_class,negotiation_arrangement,count(*) as n,
          min(nullif(expiry,date '9999-12-31'))::varchar as earliest,
          max(nullif(expiry,date '9999-12-31'))::varchar as latest,
          countif(expiry is null) as unknown_expiration,
          countif(expiry=date '9999-12-31') as sentinel_expiration
        from parsed group by all order by all""",
        [str(rates)],
    )
    columns = [c[0] for c in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def diagnostic_groups(db, rates, receipt):
    """Refresh legacy diagnostics from the checked projection, preserving audit.json."""
    groups = receipt["groups"]
    if any("sentinel_expiration" not in group for group in groups):
        groups = expiry_groups(db, rates)
    require(sum(g["n"] for g in groups) == receipt["meta"]["rate_rows"], "Price count")
    return groups


def inspect(db, source, digest, url, output):
    import hashlib
    from compression import zstd

    if source.suffix == ".zst":
        with zstd.open(source, "rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
    else:
        actual = hashfile(source)
    require(actual == digest, "Archive drift " + digest)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        part = Path(tmp) / "tables"
        subprocess.run(
            [BIN, "--input", source, "--out-dir", part],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        old = json.loads((OUT / digest / "meta.json").read_bytes())
        new = json.loads((part / "meta.json").read_bytes())
        for field in (
            "rate_rows",
            "items_processed",
            "last_updated_on",
            "provider_rows",
            "rate_provider_rows",
        ):
            require(old[field] == new[field], f"Review {field} for {digest}")
        groups = expiry_groups(db, part / "rates.parquet")
        require(sum(r["n"] for r in groups) == new["rate_rows"], "Price count")
        receipt = {
            "digest": digest,
            "url": url,
            "meta": new,
            "groups": groups,
            "hashes": {p.name: hashfile(p) for p in part.iterdir()},
        }
        (part / "audit.json").write_text(json.dumps(receipt, indent=2))
        part.rename(output / digest)
        return receipt


def run():
    with (
        reservation(25_000_000_000),
        duckdb.connect(
            config={
                "threads": 3,
                "memory_limit": "3GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        folder = data_directory(
            ROOT / "normalized/national-coverage/settings" / hashfile(BIN)
        )
        print(folder, flush=True)
        items = sorted(
            inputs(),
            key=lambda x: (x[0] not in {r.digest for r in REVIEWS.values()}, x[0]),
        )
        seen = set()
        for d, url, path in items:
            if d in seen:
                continue
            seen.add(d)
            if (folder / d / "audit.json").exists():
                receipt = json.loads((folder / d / "audit.json").read_bytes())
                require(
                    receipt["digest"] == d and receipt["url"] == url, "Source mismatch"
                )
                for name, value in receipt["hashes"].items():
                    require(
                        hashfile(folder / d / name) == value, "Setting evidence drift"
                    )
            else:
                receipt = inspect(db, path, d, url, folder)
            groups = diagnostic_groups(db, folder / d / "rates.parquet", receipt)
            print(
                d[:8],
                len(groups),
                receipt["meta"]["rate_rows"],
                "sentinel_expiration",
                sum(g["sentinel_expiration"] for g in groups),
                "unknown_expiration",
                sum(g["unknown_expiration"] for g in groups),
                flush=True,
            )


if __name__ == "__main__":
    run()

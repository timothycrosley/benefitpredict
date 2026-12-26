"""Retain dated Florida Blue medical terms with exact network and source labels."""

import hashlib
import json
import subprocess
import tempfile
from compression import zstd
from pathlib import Path

import duckdb

from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_billing import READER
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

PANELS = {
    "MBI": (
        "myBlue",
        "MyBlue",
        "myBlue",
        "9872264e77ea4472f9f8",
        "b658272b3728d4d2bc3ebd9e04670a79f0c05af8cc390a3937b7f4119015a941",
    ),
    "BCR": (
        "BlueCare",
        "BlueCare",
        "BlueCare",
        "81c3c1f432b3b618ddf7",
        "f9efb0fc6daca83cf3ff5acb93344d7f611d0549e8a446ce2d9e57d33e9f3474",
    ),
    "IBO": (
        "BlueOptions",
        "BlueOptions",
        "NetworkBlue",
        "88814eb62704ed5049ff",
        "bdf0fe1b95b5ff2be43d5f3c4fd27e7a07e785831bc1729ac8c33b65b9f0f762",
    ),
}


def cache(panel):
    _, header, _, _, digest = PANELS[panel]
    return cached_terms("floridablue", header, digest, "Florida Blue", "2026-11-02")


def cached_terms(issuer, header, digest, entity, day):
    require(issuer in ("floridablue", "oscartx", "ambetterky"), "Unknown issuer")
    reader = hashfile(READER)
    folder = ROOT / "normalized/national-coverage" / issuer / reader
    dest = folder / digest
    inputs = {"reader": reader, "network": header, "digest": digest, "codes": codes()}
    if dest.is_dir():
        proof = json.loads((dest / "evidence.json").read_bytes())
        require(
            proof["inputs"] == inputs
            and all(hashfile(dest / f) == h for f, h in proof["hashes"].items()),
            "Cache drift",
        )
        return dest
    blob = ROOT / "archive/blobs" / digest[:2] / (digest + ".gz")
    if issuer in ("oscartx", "ambetterky"):
        blob = blob.with_suffix(".json.zst")
        with zstd.open(blob, "rb") as f:
            actual = hashlib.file_digest(f, "sha256").hexdigest()
    else:
        actual = hashfile(blob)
    require(actual == digest, "Raw source drift")
    with (
        reservation(400_000_000),
        tempfile.TemporaryDirectory(dir=data_directory(folder)) as tmp,
    ):
        source = Path(tmp) / "source"
        subprocess.run(
            [
                READER,
                "--input",
                blob,
                "--out-dir",
                source,
                "--expected-network",
                header,
                "--outpatient-only",
                "--codes",
                ",".join(codes()),
            ],
            check=True,
            timeout=50 if issuer in ("oscartx", "ambetterky") else None,
        )
        meta = json.loads((source / "meta.json").read_bytes())
        require(
            meta["reporting_entity_name"] == entity
            and meta["last_updated_on"] == day
            and meta["rate_rows"]
            and meta["provider_rows"],
            "Wrong disclosure",
        )
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            require(
                not d.execute(
                    """select 1 from read_parquet(?) a anti join (select distinct provider_group_id from read_parquet(?)) b using(provider_group_id) limit 1""",
                    [
                        str(source / "rate_providers.parquet"),
                        str(source / "providers.parquet"),
                    ],
                ).fetchall(),
                "Missing referenced panel",
            )
        proof = {
            "inputs": inputs,
            "hashes": {p.name: hashfile(p) for p in source.iterdir()},
        }
        (source / "evidence.json").write_text(json.dumps(proof, indent=2))
        source.rename(dest)
    return dest


if __name__ == "__main__":
    for key in PANELS:
        print(cache(key), flush=True)

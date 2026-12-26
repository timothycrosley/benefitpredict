"""Private Texas HCSC outpatient rate verification. No route promotion."""

import json
import subprocess
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_basket import basket
from scripts.marketplace_bcbstx import ENTITY, PANELS
from scripts.marketplace_billing import READER
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def codes():
    return sorted(
        {r[0] for r in basket() if len(r[0]) == 5 and not r[0].startswith("D")}
    )


def cache(panel):
    _, _, header, _, digest = PANELS[panel]
    reader = hashfile(READER)
    folder = ROOT / "normalized/national-coverage/bcbstx" / reader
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
    require(hashfile(blob) == digest, "Raw source drift")
    with (
        reservation(1400000000),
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
        )
        meta = json.loads((source / "meta.json").read_bytes())
        require(
            meta["reporting_entity_name"] == ENTITY
            and meta["last_updated_on"] == "2026-11-16"
            and meta["rate_rows"]
            and meta["provider_rows"],
            "Wrong disclosure",
        )
        with duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "2GB",
                "max_temp_directory_size": "0GB",
            }
        ) as d:
            d.execute(
                """copy (select distinct rate_group_id,provider_group_id from read_parquet(?) a anti join (select distinct provider_group_id from read_parquet(?)) b using(provider_group_id)) to ? (compression zstd)""",
                [
                    str(source / "rate_providers.parquet"),
                    str(source / "providers.parquet"),
                    str(source / "held.parquet"),
                ],
            )
            held = d.execute(
                "select count(distinct rate_group_id),count(distinct provider_group_id) from read_parquet(?)",
                [str(source / "held.parquet")],
            ).fetchall()[0]
            require(
                held == ((1149, 50) if panel == "BAV" else (587, 28)),
                "Unexpected unresolved references",
            )
        proof = {
            "inputs": inputs,
            "held": held,
            "hashes": {p.name: hashfile(p) for p in source.iterdir()},
        }
        (source / "evidence.json").write_text(json.dumps(proof, indent=2))
        source.rename(dest)
    return dest


if __name__ == "__main__":
    for key in ("BFT", "BAV"):
        print(cache(key), flush=True)

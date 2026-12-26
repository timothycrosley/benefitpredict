"""Review retained gzip medical disclosures independently of HTTP media type."""

import gzip
import json
import subprocess
import tempfile
from pathlib import Path

import duckdb
import ijson

from scripts.marketplace_bcbstx_rates import codes
from scripts.marketplace_billing import READER
from scripts.marketplace_extensions import validate_files
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

NJ = ROOT / "raw/national-discovery/2026-10-31_AHINSMRF1.json.gz"
PIN = "b0e6358ef497669a56b342a91aff00983a81427d2c4bc4eef4e68e012fa2a323"


def networks(raw):
    labels = {}
    held = {}
    with raw.open("rb") as f:
        require(f.read(3) == b"\x1f\x8b\x08", "Expected gzip")
    with gzip.open(raw, "rb") as stream:
        for g in ijson.items(stream, "provider_references.item"):
            key = str(g["provider_group_id"])
            names = g["network_name"]
            require(
                key.isdecimal()
                and key not in labels
                and key not in held
                and isinstance(names, list)
                and names
                and all(isinstance(v, str) and v.strip() for v in names)
                and g["provider_groups"],
                "Ambiguous group",
            )
            if all(
                pg["npi"] and all(str(n) == "0" for n in pg["npi"])
                for pg in g["provider_groups"]
            ):
                held[key] = names
            else:
                labels[key] = names
    require(labels, "Missing provider references")
    return labels, held


def normalize(raw, pin, entity, date):
    receipt = json.loads(Path(str(raw) + ".retrieved.json").read_bytes())
    require(
        hashfile(raw) == receipt["sha256"] == pin
        and raw.stat().st_size == receipt["bytes"],
        "Source drift",
    )
    reader = hashfile(READER)
    inputs = {
        "source": receipt,
        "entity": entity,
        "date": date,
        "codes": codes(),
        "reader": reader,
    }
    folder = ROOT / "normalized/national-coverage/medical-gzip" / reader
    out = folder / pin
    if out.exists():
        meta = json.loads((out / "evidence.json").read_bytes())
        require(meta["inputs"] == inputs, "Cache drift")
        validate_files(out, meta["hashes"])
        return out
    labels, held = networks(raw)
    with (
        reservation(600000000),
        tempfile.TemporaryDirectory(dir=data_directory(folder)) as tmp,
    ):
        dest = Path(tmp) / "source"
        subprocess.run(
            [
                READER,
                "--input",
                raw,
                "--out-dir",
                dest,
                "--outpatient-only",
                "--codes",
                ",".join(codes()),
            ],
            check=True,
            timeout=60,
        )
        meta = json.loads((dest / "meta.json").read_bytes())
        require(
            meta["last_updated_on"] == date
            and meta["reporting_entity_name"] == entity
            and meta["rate_rows"] > 0,
            "Disclosure mismatch",
        )
        with duckdb.connect(
            config={"threads": 1, "max_temp_directory_size": "0GB"}
        ) as d:

            def groups(table):
                return {
                    str(n)
                    for (n,) in d.execute(
                        "select distinct provider_group_id from read_parquet(?)",
                        [str(dest / (table + ".parquet"))],
                    ).fetchall()
                }

            providers = groups("providers")
            refs = groups("rate_providers")
            require(
                providers == set(labels) and refs <= providers | set(held),
                "Group mismatch",
            )
            if held:
                links = dest / "rate_providers.parquet"
                links.rename(Path(tmp) / "all.parquet")
                d.execute(
                    """copy (from read_parquet(?) semi join (select distinct provider_group_id from read_parquet(?)) using(provider_group_id)) to ? (compression zstd)""",
                    [
                        str(Path(tmp) / "all.parquet"),
                        str(dest / "providers.parquet"),
                        str(links),
                    ],
                )
                require(
                    groups("rate_providers") == refs - set(held),
                    "Invalid reference filter",
                )
                meta["raw_rate_provider_rows"] = meta["rate_provider_rows"]
                meta["rate_provider_rows"] = d.execute(
                    "select count(*) from read_parquet(?)", [str(links)]
                ).fetchone()[0]
                (dest / "meta.json").write_text(json.dumps(meta))
        (dest / "held_zero_npi.json").write_text(json.dumps(held, sort_keys=True))
        (dest / "groups.json").write_text(json.dumps(labels, sort_keys=True))
        (dest / "evidence.json").write_text(
            json.dumps(
                {
                    "inputs": inputs,
                    "hashes": {p.name: hashfile(p) for p in dest.iterdir()},
                },
                indent=2,
            )
        )
        dest.rename(out)
        print(len(labels), meta["rate_rows"])
    return out


def apply(db, folder):
    """Keep a recovered endpoint distinct from price attribution."""
    from scripts.marketplace_supply import attempts

    if not folder:
        old = db.execute(
            "select version from imported where name='medical_gzip'"
        ).fetchone()
        if not old:
            return
        folder = Path(old[0])
    proof = folder / "evidence.json"
    require(
        hashfile(proof)
        == "d2efa49f998dc7e509f8a7a125b771853e5af4866d8c6f7852e3bcb1926af77d",
        "Changed medical cache",
    )
    info = json.loads(proof.read_bytes())
    validate_files(folder, info["hashes"])
    rates = info["inputs"]["source"]
    require(rates["sha256"] == PIN, "Wrong retained source")
    directory = NJ.parent / "91762-md-provider.json"
    reference = json.loads(Path(str(directory) + ".retrieved.json").read_bytes())
    require(
        reference["sha256"]
        == "e19f3d6a3fd691503e0a2fe9301faa7eb331b72bc14f6048357844a691fc8868"
        and hashfile(directory) == reference["sha256"],
        "Directory changed",
    )
    with db:
        attempts(db, "nj_medical", [dict(r, at=r["time"]) for r in [rates, reference]])
        db.execute(
            "create table if not exists medical_cache(sha primary key,path,groups_valid,zero_npi_held,rate_rows,provider_rows)"
        )
        meta = json.loads((folder / "meta.json").read_bytes())
        db.execute(
            "replace into medical_cache values(?,?,?,?,?,?)",
            (
                PIN,
                str(folder),
                len(json.loads((folder / "groups.json").read_bytes())),
                len(json.loads((folder / "held_zero_npi.json").read_bytes())),
                meta["rate_rows"],
                meta["provider_rows"],
            ),
        )
        db.execute("replace into imported values('medical_gzip',?)", (str(folder),))


if __name__ == "__main__":
    print(normalize(NJ, PIN, "AmeriHealth Insurance Co, Inc.", "2026-10-31"))

"""Read padded hospital admission codes only from reviewed exchange networks."""

import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_setting import BIN, inputs
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

NETWORK = re.compile(
    r"_Insurer_([A-Za-z-]+-Provider-Network)_([A-Z]{2})NETWORKEXGN_in-network-rates.json.gz$"
)
DAY = "2026-12-01"


def admission_key(system, code):
    if system == "MS-DRG" and re.fullmatch(r"0?[0-9]{3}", code) and int(code) > 0:
        return "MS-DRG-" + code[-3:]
    return None


def extract(job):
    folder, evidence, digest, url, source, network, state = job
    dest = folder / digest
    if dest.exists():
        record = json.loads((dest / "audit.json").read_bytes())
        require(record["source"] == url and record["network"] == network, "Route drift")
        for name, sha in record["hashes"].items():
            require(hashfile(dest / name) == sha, "Admission cache drift")
        return record
    require(hashfile(source) == digest, "Changed archive")
    prior = json.loads((evidence / digest / "audit.json").read_bytes())
    require(
        prior["url"] == url and prior["meta"]["last_updated_on"] == DAY,
        "Changed setting evidence",
    )
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        part = Path(tmp) / "filtered"
        # Re-read the raw blocks. A price alongside a percentage, per diem or
        # revenue-code condition must be rejected as a whole.
        result = subprocess.run(
            [
                BIN,
                "--input",
                source,
                "--out-dir",
                part,
                "--outpatient-only",
                "--include-inpatient-drg",
                "--expected-network",
                network,
                "--codes",
                ",".join(f"{n:04d}" for n in range(1, 1000)),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        require(result.returncode == 0, result.stderr[-400:])
        meta = json.loads((part / "meta.json").read_bytes())
        for key in (
            "items_processed",
            "last_updated_on",
            "provider_rows",
            "reporting_entity_name",
        ):
            require(meta[key] == prior["meta"][key], "Disclosure drift " + state)
        path = part / "rates.parquet"
        with duckdb.connect(config={"threads": 1}) as db:
            codes = db.execute(
                """select distinct billing_code_type,billing_code from read_parquet(?)""",
                [str(path)],
            ).fetchall()
            require(all(admission_key(*r) for r in codes), "Bad admission code")
            require(
                not db.execute(
                    """select 1 from read_parquet(?) where setting!='inpatient'
                or negotiation_arrangement!='ffs' or billing_class!='institutional'
                or negotiated_type!='negotiated' or modifiers!='' or service_codes!=''
                or try_cast(expiration_date as date) is null or cast(expiration_date as date) < ?::date
                limit 1""",
                    [str(path), DAY],
                ).fetchall(),
                "Review admission terms",
            )
        record = {
            "state": state,
            "network": network,
            "source": url,
            "digest": digest,
            "codes": len(codes),
            "rates": meta["rate_rows"],
            "hashes": {f.name: hashfile(f) for f in part.iterdir()},
        }
        (part / "audit.json").write_text(json.dumps(record, indent=2))
        part.rename(dest)
        print(state, len(codes), meta["rate_rows"], flush=True)
        return record


def run():
    with reservation(12_000_000_000):
        key = hashfile(BIN)
        evidence = ROOT / "normalized/national-coverage/settings" / key
        folder = data_directory(ROOT / "normalized/national-coverage/admissions" / key)
        jobs = []
        for d, url, path in inputs():
            match = NETWORK.search(url)
            if match:
                name, state = match.groups()
                network = name if state in ("MA", "NY") else name.replace("-", " ")
                jobs.append((folder, evidence, d, url, path, network, state))
        require(
            len(jobs) == len({job[-1] for job in jobs}) == 28,
            "Review network inventory",
        )
        with ThreadPoolExecutor(max_workers=3) as workers:
            rows = list(
                workers.map(
                    extract, sorted(jobs, key=lambda j: j[-1] not in ("TX", "FL"))
                )
            )
        (folder / "inventory.json").write_text(json.dumps(rows, indent=2))
        print(folder, flush=True)


if __name__ == "__main__":
    run()

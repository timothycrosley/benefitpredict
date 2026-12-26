"""Build a self-contained, private, offline browser for corroborated units."""

import base64
import gzip
import json
import sys
import tempfile
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def build(source):
    manifest = json.loads((source / "manifest.json").read_bytes())
    require(manifest["private"], "Unexpected source")
    payload = {}
    with (
        reservation(500000000) as root,
        duckdb.connect(
            config={
                "threads": 2,
                "memory_limit": "6GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        out = Path(
            tempfile.mkdtemp(
                prefix="verified-web-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        for state, meta in manifest["states"].items():
            path = source / state / "participation.parquet"
            require(hashfile(path) == meta["sha256"], "Source changed")
            names = json.loads(Path("site/us/data", state + ".json").read_bytes())
            grouped = db.execute(
                """select county,code,provider,city,cents,basis,billing_class,role,snapshot::varchar,directory_date::varchar,
                source_sha,network,setting,modifier,disclosure_level,expiration_date::varchar,service_codes,list(plan_id order by plan_id) plans
                from read_parquet(?) where year=2027 and state=? group by all order by county,code,cents,provider,city,basis,role,source_sha""",
                [str(path), state],
            )
            counties = {}
            n = 0
            while batch := grouped.fetchmany(5000):
                for county, code, *row in batch:
                    counties.setdefault(county, {}).setdefault(code, []).append(row)
                    n += len(row[-1])
            require(
                n == sum(r["price_links"] for r in meta["stats"]), "Incomplete export"
            )
            payload[state] = {}
            for county, data in counties.items():
                plain = json.dumps(data, separators=(",", ":")).encode()
                packed = gzip.compress(plain, compresslevel=5, mtime=0)
                require(gzip.decompress(packed) == plain, "Bad compression")
                payload[state][county] = [
                    names[county][0],
                    base64.b64encode(packed).decode(),
                ]
        template = Path(__file__).with_name("marketplace_evidence.html").read_text()
        page = out / "index.html"
        page.write_text(
            template.replace(
                "EVIDENCE_DATA", json.dumps(payload).replace("<", r"\u003c")
            )
        )
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "source": source.name,
                    "source_sha": hashfile(source / "manifest.json"),
                    "sha256": hashfile(page),
                },
                indent=2,
            )
        )
        print(page, page.stat().st_size, flush=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]))

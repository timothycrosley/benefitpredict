"""Review Arkansas professional ED competition. Never infer hospital participation."""

import hashlib
import json
import os
from pathlib import Path

import duckdb

from scripts.discovery_centene_acute import project
from scripts.discovery_centene_geography import CONFIG
from scripts.discovery_ed_ar_al import SOURCES
from scripts.discovery_ed_oh import terms
from scripts.discovery_rates import digest, require
from scripts.discovery_service_competition import REPORT

ROOT = Path("build/discovery-va-consumer")
SITE = ROOT / "ar-al-professional.parquet"
OUT = ROOT / "ar-peers.parquet"


def main():
    os.umask(0o077)
    folder, first, second, label = SOURCES["AR"]
    manifest = REPORT / folder / "evidence.json"
    require(
        digest(manifest) == first
        and digest(SITE)
        == "2b19a292ac7cefa93470f3508425a31d1828aecc483708f9e0d0eef7c108d683",
        "Site evidence",
    )
    source = Path(json.loads(manifest.read_bytes())["source"])
    require(digest(source / "evidence.json") == second, "Typed panel")
    pins = json.loads((source / "evidence.json").read_bytes())["hashes"]
    groups = (source / "groups.json").read_bytes()
    require(hashlib.sha256(groups).hexdigest() == pins["groups.json"], "Labels")
    with duckdb.connect(config=CONFIG) as db:
        ids = db.execute(
            """select distinct npi from read_parquet(?) where state='AR' and locality and emergency and same_county and versions=1 and hospitals=1 and variants=1""",
            [str(SITE)],
        ).fetchall()
        require(len(ids) == 1, "Unique subject")
        for name in ["rates", "rate_providers", "providers"]:
            with os.fdopen(os.memfd_create(name), "wb") as buf:
                buf.write((source / (name + ".parquet")).read_bytes())
                buf.flush()
                fd = Path(f"/proc/self/fd/{buf.fileno()}")
                require(digest(fd) == pins[name + ".parquet"], "Input changed")
                if name == "providers":
                    project(db, fd, [ids[0][0]], OUT)
                else:
                    db.execute(
                        f"create temp table {name} as from read_parquet(?)", [str(fd)]
                    )
        terms(db, OUT, json.loads(groups), label)
        print(
            db.execute(
                "select count(distinct billing_key),count(distinct business_name),count(distinct provider_group_id) from read_parquet(?) where npi is not null",
                [str(OUT)],
            ).fetchall()
        )


if __name__ == "__main__":
    main()

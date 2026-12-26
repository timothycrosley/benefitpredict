"""Bounded OH registry replay. Private cohort and anonymous peer-billing groups."""

import hashlib
import json
import os
from pathlib import Path

import duckdb

from scripts.discovery_centene_acute import project
from scripts.discovery_centene_ed import CODES, verify
from scripts.discovery_centene_geography import CONFIG, DIRECTORY, REG, norm
from scripts.discovery_ed_registry import summary
from scripts.discovery_ed_streets import review
from scripts.discovery_rates import digest, require
from scripts.discovery_service_competition import PINS, REPORT


def review_oh(db):
    for st in review(db, DIRECTORY / "addresses.parquet", oh_only=True):
        require(st == "OH", "Panel")
        db.execute("create temp table candidates as from clean")
    require(
        db.execute("select count(distinct npi) from candidates").fetchone() == (30,),
        "Cohort",
    )
    require(REG.stat().st_size == 99964299, "Registry size")
    db.execute(
        """create temp table registry as select npi,kind,state,county,postal,city,tax from read_parquet(?) semi join candidates using(npi) where state='OH'""",
        [str(REG)],
    )
    require(summary(db)["focused"] == [("OH", 1, 1, 1, 19)], "Focused drift")
    db.execute(
        """create temp table focused as select * from reviewed where locality and emergency and same_county and versions=1 and hospitals=1 and variants=1"""
    )
    return db.execute("select distinct npi from focused").fetchone()[0]


def terms(db, peers, group_names, label=PINS["OH"][3]):
    q = db.execute(
        """with typed as (select *,count(*) over(partition by rate_group_id) multiplicity from rates)
    select *,npi is not null hit from read_parquet(?) join rate_providers using(provider_group_id) join typed using(rate_group_id) where billing_code in (from unnest(?))""",
        [str(peers), CODES],
    )
    cols = [v[0] for v in q.description]
    out = {c: [] for c in CODES}
    for r in q.fetchall():
        row = dict(zip(cols, r))
        row["labels"] = group_names[str(row["provider_group_id"])]
        out[row["billing_code"]].append(row)
    for code, rows in out.items():
        possible = [
            r
            for r in rows
            if r["billing_class"] == "professional"
            and not r["modifiers"]
            and (
                r["service_codes"] in ("00", "CSTM-00")
                or not r["service_codes"]
                or "23" in r["service_codes"].split(",")
            )
        ]
        names = {norm(r["business_name"]) for r in possible}
        ok = (
            len(names) == 1
            and bool(next(iter(names)))
            and verify(rows, label, next(iter(names)))
            and all(r["service_codes"] == "23" for r in possible)
        )
        print(
            code,
            len({r["provider_group_id"] for r in possible}),
            len({r["rate_group_id"] for r in possible}),
            len({r["negotiated_rate"] for r in possible}),
            ok,
        )


def main():
    os.umask(0o077)
    path = Path("build/discovery-va-consumer/oh-ed")
    path.mkdir(exist_ok=False, mode=0o700)
    with duckdb.connect(config=CONFIG) as db:
        npi = review_oh(db)
        db.execute(
            "copy (from focused order by all) to ? (format parquet)",
            [str(path / "site.parquet")],
        )
        source = Path(
            json.loads((REPORT / PINS["OH"][0] / "evidence.json").read_bytes())[
                "source"
            ]
        )
        pins = json.loads((source / "evidence.json").read_bytes())["hashes"]
        groups = (source / "groups.json").read_bytes()
        require(
            hashlib.sha256(groups).hexdigest() == pins["groups.json"],
            "Label drift",
        )
        with os.fdopen(os.memfd_create("providers"), "wb") as buf:
            buf.write((source / "providers.parquet").read_bytes())
            buf.flush()
            fd = Path(f"/proc/self/fd/{buf.fileno()}")
            require(digest(fd) == pins["providers.parquet"], "Provider drift")
            project(db, fd, [npi], path / "peers.parquet")
        terms(db, path / "peers.parquet", json.loads(groups))


if __name__ == "__main__":
    main()

"""Review exact medical panels in multi-network Anthem disclosures."""

import gzip
import json
import re
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_billing import READER, read
from scripts.marketplace_billing_bundle import prepare, supplement
from scripts.marketplace_billing_directory import match, support
from scripts.marketplace_discovery import DEST
from scripts.marketplace_multipart import INDEX
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SOURCES = {
    "MO": (
        "Missouri",
        "MO_JBMSMED0001",
        "364fad243d10d4e839d2373fbbdb33704a4b9f529d77e2e2b2ef5ae07dd6c879",
        "MO Pathways Essential",
    ),
    "IN": (
        "Indiana",
        "IN_JBGLMED0001",
        "9428fc73092113306b6082369bdec239af54076703c266e56a46fddb7bcd61c0",
        "IN Pathways Essential-WGS Only",
    ),
}
DIRECTORIES = {
    "MO": {
        "412ac6fe2be0666c": "4b4d79bb27465d8fb53cb18e1e13f4bf46458002f1768c06f3e1f96895db7c6c",
        "250ad007b1d0c39f": "4b0c73b5c88a0a4e1fdeee1c54ad7e8e0d69aa2a7c39f8d77881a9f53a3245b7",
    },
    "IN": {
        "37c73e30849f8151": "ba4cef21db561d73005e197fec75d9c70810cd9d4ea0c9d8ce6a3d80d83ba4b7",
        "25d178051ffcab7f": "6da25125ca7224c7b3ffb1d5c40f34bc2abb8cdb5d95cb63cd12ac616897c92a",
    },
}


def route_for(state):
    entity, file, digest, network = SOURCES[state]
    return {
        "filter_network": True,
        "state": state,
        "digest": digest,
        "entity": "Anthem Blue Cross and Blue Shield " + entity,
        "network": network,
        "source": "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/"
        + file
        + ".json.gz",
    }


def ingest(state):
    route = route_for(state)
    folder = data_directory(
        ROOT / "normalized/national-coverage/panels" / hashfile(READER)
    )
    read((folder, route))
    return folder / route["digest"]


def panel_ids(lines, panel):
    seen = set()
    selected = set()
    for line in lines:
        if line.strip() == b'"in_network":[':
            require(seen and selected, "Missing medical panel")
            return selected
        m = re.match(
            rb'^\{"provider_group_id":([0-9]+),"network_name":(\[[^\]]+\]),"provider_groups":\[',
            line,
        )
        require(m is not None, "Unexpected provider reference")
        key = int(m[1])
        require(key not in seen, "Repeated provider group ID")
        seen.add(key)
        if panel in json.loads(m[2]):
            selected.add(key)
    raise ValueError("Truncated provider references")


def inspect(job):
    state, out, score = job
    route = route_for(state)
    src = ingest(state)
    folder = data_directory(out / state)
    digest = route["digest"]
    paths = []
    for key, sha in DIRECTORIES[state].items():
        path = ROOT / "raw/parity20" / ("provider-" + key)
        require(hashfile(path) == sha, "Directory drift")
        paths.append(str(path))
    with gzip.open(ROOT / "archive/blobs" / digest[:2] / (digest + ".gz")) as f:
        for _ in range(4):
            next(f)
        require(next(f).strip() == b'"provider_references":[', "Unexpected header")
        selected = panel_ids(f, route["network"])
    inv = sqlite3.connect((DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        ids = [
            r[0]
            for r in inv.execute(
                """select distinct id from disclosure d join source s using(url)
         join offering o on o.plan=d.id where d.sha=? and d.url=? and s.sha=? and o.state=? and o.basis='exact'
         and o.name like ? order by id""",
                (
                    INDEX,
                    route["source"],
                    digest,
                    state,
                    "Pathway Essentials%" if state == "MO" else "Anthem Essential%",
                ),
            )
        ]
    finally:
        inv.close()
    require(len(ids) == (3 if state == "MO" else 13), "Plan index mismatch")
    with (
        tempfile.TemporaryDirectory(dir=folder) as tmp,
        duckdb.connect(
            config={
                "threads": 4,
                "temp_directory": tmp,
                "memory_limit": "10GB",
                "max_temp_directory_size": "8GB",
            }
        ) as db,
    ):
        q = db.execute
        for name in ["providers", "plans", "prices"]:
            db.read_parquet(str(STAGE / state / (name + ".parquet"))).create_view(
                "original_" + name
            )
        q(
            "create temp table catalog as from original_plans where year=2027 and evidence='exact' and plan_id in (from unnest(?))",
            [ids],
        )
        q("create temp table routes as select distinct county,network from catalog")
        require(
            not q(
                """from original_plans semi join routes using(county,network) where plan_id not in (from unnest(?)) limit 1""",
                [ids],
            ).fetchall(),
            "Shared network label",
        )
        require(
            not q(
                """from routes anti join (from original_prices where list_contains(sources,?)) using(network) limit 1""",
                [digest],
            ).fetchall(),
            "Unknown network",
        )
        q(
            "create temp table source_groups as select distinct provider_group_id from read_parquet(?)",
            [str(src / "rate_providers.parquet")],
        )
        require(
            not q(
                "from source_groups where provider_group_id not in (from unnest(?)) limit 1",
                [sorted(selected)],
            ).fetchall(),
            "Wrong network",
        )
        stats = prepare(db, state, src, Path(tmp), linked_only=True)
        require(stats[0] == 0, "Unresolved groups")
        supplement(db, route, folder)
        print(
            state,
            stats,
            q(
                "select count(*), count(distinct county),count(distinct code) from additions"
            ).fetchall(),
            flush=True,
        )
        db.read_parquet(str(folder / "roster.parquet")).create_view("billing")
        match(db, paths)
        support(db, dict(route, plans=ids))
        q(
            """copy (select a.*,s.network is null as new_service from supported a
          semi join read_parquet(?) using(code) left join (from read_parquet(?) where state=?) s using(network,county,code))
          to ? (compression zstd)""",
            [
                str(score / "basket.parquet"),
                str(score / "services.parquet"),
                state,
                str(folder / "supported.parquet"),
            ],
        )
        q(
            "copy (from directory) to ? (compression zstd)",
            [str(folder / "practices.parquet")],
        )
        counts = q(
            """select count(distinct npi),count(distinct (plan_id,county,code)),count(distinct (plan_id,county,code)) filter(new_service),count(distinct (plan_id,county)),count(distinct plan_id) from read_parquet(?)""",
            [str(folder / "supported.parquet")],
        ).fetchall()[0]
        print(state, counts, flush=True)
        (folder / "evidence.json").write_text(
            json.dumps(
                {
                    "index": INDEX,
                    "route": route,
                    "plans": ids,
                    "directories": DIRECTORIES[state],
                    "score": score.name,
                    "counts": counts,
                    "files": {p.name: hashfile(p) for p in folder.glob("*.parquet")},
                },
                indent=2,
            )
        )


def run():
    with reservation(30000000000):
        out = Path(tempfile.mkdtemp(prefix="panels-", dir=data_directory(DEST)))
        print(out, flush=True)
        inv = sqlite3.connect(
            (DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True
        )
        score = Path(
            inv.execute("select version from imported where name='score'").fetchone()[0]
        )
        inv.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            for f in [pool.submit(inspect, (st, out, score)) for st in SOURCES]:
                f.result()


if __name__ == "__main__":
    run()

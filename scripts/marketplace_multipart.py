"""Check multipart medical disclosures independently before merging practice IDs."""

import json
import sqlite3
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_billing import READER, read
from scripts.marketplace_billing_bundle import prepare, supplement
from scripts.marketplace_billing_directory import match, support
from scripts.marketplace_discovery import DEST
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DIRECTORIES = {
    "e4f1a5ecb60e00cb": "5694c531dca3280665a6fe388b0509af95a2a9a06fb62e904b317b16f479ea49",
    "5ebe85b936c8cbc2": "9c360c24fea7ab43d0edd9ad0d710caa5816b450e5de2baa8047a5fce8fa5bcd",
    "59c2b06f2b7ae540": "36a3a4f0611094b31b2121d85d24e213c45269371a696300b38a65cf8118592f",
}
PARTS = [
    "5f75641f849cd44fd0f63bd8b636c90167374dba9691800166c05c383e621a04",
    "b33ce93f99f837cae501e9e3df3ba1b1553921aa54a2734615dbed66be2b441d",
]
INDEX = "67b414c8b950d64ebd2f7a595e1089e5f3c5316a3c7d848590fc0f249f96c755"


def part(job):
    out, paths, ids, route = job
    folder = data_directory(
        ROOT / "normalized/national-coverage/billing" / hashfile(READER)
    )
    read((folder, route))
    work = data_directory(out / route["digest"])
    with (
        tempfile.TemporaryDirectory(dir=work) as tmp,
        duckdb.connect(
            config={
                "threads": 3,
                "temp_directory": tmp,
                "memory_limit": "6GB",
                "max_temp_directory_size": "3GB",
            }
        ) as db,
    ):
        q = db.execute
        for n in ["plans", "prices", "providers"]:
            db.read_parquet(str(STAGE / "NH" / (n + ".parquet"))).create_view(
                "original_" + n
            )
        q(
            "create temp table catalog as from original_plans where plan_id in (from unnest(?)) and year=2027 and evidence='exact'",
            [ids],
        )
        require(
            q("select count(*),count(distinct plan_id) from catalog").fetchall()
            == [(120, 12)],
            "Plan drift",
        )
        q("create table routes as select distinct network,county from catalog")
        require(
            not q(
                """from routes anti join (from original_prices where list_contains(sources,?))
            using(county,network) limit 1""",
                [route["digest"]],
            ).fetchall(),
            "Prior attribution missing",
        )
        prepare(db, "NH", folder / route["digest"], Path(tmp))
        supplement(db, route, work)
        db.read_parquet(str(work / "roster.parquet")).create_view("billing")
        match(db, paths)
        support(db, dict(route, plans=ids))
        q(
            "copy (from supported) to ? (compression zstd)",
            [str(work / "supported.parquet")],
        )
        q(
            """copy (select distinct county,provider_id,provider,city,org from directory) to ? (compression zstd)""",
            [str(work / "practices.parquet")],
        )
        print(
            route["source"], q("select count(*) from supported").fetchall(), flush=True
        )


def record(out):
    evidence = json.loads((out / "evidence.json").read_bytes())
    for name, sha in evidence["hashes"].items():
        require(hashfile(out / name) == sha, "Multipart evidence drift")
    require(
        [r["digest"] for r in evidence["routes"]] == PARTS
        and evidence["index"] == INDEX
        and evidence["directories"] == DIRECTORIES,
        "Source drift",
    )
    db = sqlite3.connect(DEST / "inventory.sqlite", timeout=30)
    try:
        score = db.execute(
            "select version from imported where name='score'"
        ).fetchone()[0]
        require(evidence["score"] == Path(score).name, "Recheck against updated score")
        with db:
            db.execute(
                "create table if not exists multipart_review(sha,score,folder,checked_at,primary key(sha,score))"
            )
            db.execute(
                "create table if not exists multipart_result(folder primary key,score,clinicians,units,new_units)"
            )
            db.execute(
                "replace into multipart_result values(?,?,?,?,?)",
                (str(out), score, *evidence["counts"]),
            )
            db.executemany(
                "replace into multipart_review values(?,?,?,datetime('now'))",
                [(sha, score, str(out)) for sha in PARTS],
            )
    finally:
        db.close()


def run():
    with reservation(15_000_000_000):
        out = Path(tempfile.mkdtemp(prefix="multipart-", dir=data_directory(DEST)))
        print(out, flush=True)
        paths = []
        for key, digest in DIRECTORIES.items():
            p = ROOT / "raw/parity20" / ("provider-" + key)
            require(hashfile(p) == digest, "Directory drift")
            paths.append(str(p))
        db = sqlite3.connect(
            (DEST / "inventory.sqlite").as_uri() + "?mode=ro", uri=True
        )
        routes = []
        for i, sha in enumerate(PARTS, 1):
            url = f"https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/NH_HXABMED0000_0{i}_02.json.gz"
            require(
                db.execute(
                    "select 1 from source where sha=? and url=?", (sha, url)
                ).fetchone(),
                "Source mismatch",
            )
            routes.append(
                {
                    "state": "NH",
                    "digest": sha,
                    "network": "NH - HIX Individual On Exchange",
                    "entity": "Anthem Blue Cross and Blue Shield New Hampshire",
                    "source": url,
                }
            )
        ids = [
            p
            for (p,) in db.execute(
                """select distinct id from (select id,sid from disclosure where sha=? and url in (?,?) and id like '96751NH%'
                 group by id,sid having count(distinct url)=2) order by id""",
                (INDEX, *[r["source"] for r in routes]),
            )
        ]
        require(len(ids) == 12, "Index mismatch")
        score = Path(
            db.execute("select version from imported where name='score'").fetchone()[0]
        )
        db.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(part, [(out, paths, ids, r) for r in routes]))
        with duckdb.connect(
            config={"threads": 3, "max_temp_directory_size": "0GB"}
        ) as con:
            q = con.execute
            q(
                """create table units as select distinct plan_id,network,county,code,role,modifier,basis,cents,source_sha,org,provider,city,npi,billing_npi
            from (select *,split_part(filename,'/',-2) source_sha from read_parquet(?,filename=true)) p
            join read_parquet(?) s using(county,source_sha,provider_id,org)""",
                [str(out / "*/practices.parquet"), str(out / "*/supported.parquet")],
            )
            q(
                """create table eligible as select * from units semi join read_parquet(?) using(code)
              qualify count(distinct (org,city,cents)) over(partition by network,county,provider,code,role,modifier,basis)=1""",
                [str(score / "basket.parquet")],
            )
            q(
                """copy (select e.*,s.network is null as new_service from eligible e left join
            (from read_parquet(?) where state='NH') s using(county,network,code)) to ? (compression zstd)""",
                [str(score / "services.parquet"), str(out / "review.parquet")],
            )
            counts = q(
                """select count(distinct npi),count(distinct (county,plan_id,code)),count(distinct (county,plan_id,code)) filter(new_service) from read_parquet(?)""",
                [str(out / "review.parquet")],
            ).fetchall()[0]
            print(counts, flush=True)
            (out / "evidence.json").write_text(
                json.dumps(
                    {
                        "index": INDEX,
                        "plans": ids,
                        "routes": routes,
                        "directories": DIRECTORIES,
                        "score": score.name,
                        "counts": counts,
                        "hashes": {
                            str(p.relative_to(out)): hashfile(p)
                            for p in out.rglob("*.parquet")
                        },
                    },
                    indent=2,
                )
            )

        record(out)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with reservation(200_000_000):
            record(Path(sys.argv[1]))
    else:
        run()

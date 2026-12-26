"""Supplemental private issuer documents and diagnostics. No release writes."""

import json
from pathlib import Path

import duckdb

from scripts.marketplace_extensions import validate_files
from scripts.marketplace_supply import attempts, load
from scripts.national_release import hashfile
from scripts.national_verify import require


def hp(db, path):
    require(
        hashfile(path / "metadata.json")
        == "b74e24235b0fd8371d268dee9a0c07845dcb3bd5ebea022a02a385383c4fb8bc",
        "HP drift",
    )
    meta = load(path, "metadata")
    validate_files(path, meta["files"])
    require(
        meta["prior"]
        == db.execute("select version from imported where name='minnesota'").fetchone()[
            0
        ],
        "MN source",
    )
    benefits, checks, dirs = [
        load(path, n) for n in ("benefits", "checks", "directories")
    ]
    with duckdb.connect(config={"threads": 1}) as d:
        docs = d.execute(
            """select e.plan_id,e.county,e.network_name,e.directory_key,e.additional_benefits,
            e.benefit_source_sha from read_parquet(?) e semi join read_parquet(?) p
            on e.plan_id=p.plan_id and e.benefit_source_sha=p.sha256 and e.directory_key=p.directory_key
            where e.additional_benefits<>e.existing_standard_terms and not e.premium_ready""",
            [str(path / "evidence.parquet"), str(path / "documents.parquet")],
        ).fetchall()
    require(
        len(docs) == len({(r[0], r[1]) for r in docs}) == 750
        and sum(r[4] for r in docs) == 528,
        "HP count",
    )
    for pid, county, network, key, new, sha in docs:
        require(
            db.execute(
                "select o.name,s.standard_benefits from offering o join official_supply s using(state,plan,county) where o.plan=? and o.county=?",
                (pid, county),
            ).fetchone()
            == (network, int(not new))
            and network == dirs[key]["network_name"]
            and sha in meta["source_urls"].values(),
            "HP identity",
        )
    for pid, terms in benefits.items():
        require(
            terms["variant"] == "01"
            and terms["sha256"] == meta["source_urls"][terms["source"]],
            "Benefit mismatch",
        )
        db.execute("insert into official_benefit values(?,?)", (pid, json.dumps(terms)))
        db.execute(
            "update official_supply set standard_benefits=1 where plan=?", (pid,)
        )
    for pid, check in checks.items():
        terms = json.loads(
            db.execute(
                "select terms from official_benefit where plan=?", (pid,)
            ).fetchone()[0]
        )
        require(
            terms.pop("free_primary_visits") == check["annual_shared_free_visits"] == 4,
            "Visit limit",
        )
        terms["visit_pool"] = check
        db.execute(
            "update official_benefit set terms=? where plan=?", (json.dumps(terms), pid)
        )
    db.executemany(
        "insert into official_resource values(?,'directory',?,?,'2027 network guide only')",
        [
            (pid, network, dirs[key]["url"])
            for pid, network, key in sorted({(r[0], r[2], r[3]) for r in docs})
        ],
    )
    db.executemany(
        "insert or ignore into source values(?,?)", meta["source_urls"].items()
    )


def resources(db, path, maine):
    require(
        hashfile(path / "metadata.json")
        == "4a23f6452a480aa6ac0811403129cb803dda618ab53b35767715b84ac2c5874a",
        "Resource drift",
    )
    meta = load(path, "metadata")
    validate_files(path, meta["files"])
    attempts(db, "resource", meta["attempts"])
    db.execute(
        "create table if not exists resource_proof(plan,kind,detail,primary key(plan,kind))"
    )
    db.execute("delete from resource_proof")
    for r in load(path, "sources"):
        require(r["year"] == 2027 and r["state"] == r["plan_id"][5:7], "Resource year")
        db.execute(
            "insert into resource_proof values(?,?,?)",
            (r["plan_id"], r["kind"], json.dumps(r)),
        )
        db.execute(
            "insert into official_resource values(?,?,?,?,?)",
            (r["plan_id"], r["kind"], r["label"], r["url"], r["status"]),
        )
    require(
        hashfile(maine)
        == "17a0c4ebead121fb0ed8a7396d0bdb70b37d25348e6c7b7027e78dc937d8d235",
        "Maine drift",
    )
    grid = json.loads(maine.read_bytes())
    db.execute(
        "create table if not exists plan_document(variant primary key,plan,detail)"
    )
    db.execute("delete from plan_document")
    require(
        len(grid["documents"]) == 27 and len(grid["held"]) == 2, "Maine document count"
    )
    for variant, r in grid["documents"].items():
        pid = r["hios_id"]
        require(
            variant == r["variant_id"]
            and pid == variant[:-3]
            and pid not in grid["held"]
            and "On EXCHANGE" in r["section"]
            and db.execute(
                "select 1 from filing_review where state='ME' and plan=?", (pid,)
            ).fetchone(),
            "Maine issuer scope",
        )
        db.execute(
            "insert into plan_document values(?,?,?)", (variant, pid, json.dumps(r))
        )
        db.execute(
            "insert into official_resource values(?,'SBC',?,?,'issuer document link')",
            (pid, variant, r["sbc"]),
        )
        db.execute(
            "insert or ignore into contribution values('document_binding',?,'discovery',?)",
            (variant, hashfile(maine)),
        )
    db.executemany(
        "insert or ignore into source values(?,?)",
        [(r["url"], r["sha256"]) for r in grid["sources"].values()],
    )


def enrich(db, folders):
    prior = db.execute(
        "select version from imported where name='enrichment'"
    ).fetchone()
    if not folders and not prior:
        return
    hp_path, resource, maine, blue_path = map(Path, folders or json.loads(prior[0]))
    with db:
        hp(db, hp_path)
        blue(db, blue_path)
        resources(db, resource, maine)
        db.execute(
            "replace into imported values('enrichment',?)",
            (json.dumps(list(map(str, (hp_path, resource, maine, blue_path)))),),
        )


def blue(db, path):
    require(
        hashfile(path / "metadata.json")
        == "7a31870749f62565eea04b9e1759c18c6cc6d81550d08ee4a5ad8a2993ca508e",
        "Changed Blue plans",
    )
    meta = load(path, "metadata")
    validate_files(path, meta["files"])
    designs = load(path, "benefits")
    with duckdb.connect(config={"threads": 1}) as d:
        rows = d.execute(
            "select plan_id,county,network_name,summary_sha from read_parquet(?) where additional_benefits and not existing_standard_terms and not premium_ready",
            [str(path / "evidence.parquet")],
        ).fetchall()
        require(
            len(rows) == 114 and len({r[0] for r in rows}) == 13, "New Blue benefits"
        )
        for pid, county, network, sha in rows:
            terms = designs[pid]
            require(
                terms["variant"] == "01"
                and terms["sha256"] == sha
                and db.execute(
                    "select 1 from offering where plan=? and county=? and name=?",
                    (pid, county, network),
                ).fetchone(),
                "Plan design mismatch",
            )
            db.execute(
                "insert or ignore into official_benefit values(?,?)",
                (pid, json.dumps(terms)),
            )
            db.execute(
                "update official_supply set standard_benefits=1 where plan=? and county=?",
                (pid, county),
            )
        db.executemany(
            "insert into official_resource values(?,'formulary',?,?,?)",
            d.execute(
                "select plan_id,link,document,basis from read_parquet(?)",
                [str(path / "formulary_links.parquet")],
            ).fetchall(),
        )
    db.executemany(
        "insert or ignore into source values(?,?)", meta["source_urls"].items()
    )

"""Load reviewed Aspirus base benefits into the private discovery ledger."""

import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from scripts.marketplace_extensions import validate_files
from scripts.marketplace_minnesota_aspirus import URLS
from scripts.marketplace_supply import attempts, load
from scripts.national_release import hashfile
from scripts.national_verify import require

PIN = "646115ccb0f78ed32c834d0f27cc01fbad84c4e2d90515502a9b48431ebb1060"


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='aspirus'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    path = Path(folder)
    require(hashfile(path / "metadata.json") == PIN, "Changed Aspirus supplement")
    meta = load(path, "metadata")
    validate_files(path, meta["files"])
    require(
        meta["private"]
        and db.execute("select version from imported where name='minnesota'").fetchone()
        == (meta["prior"],),
        "Aspirus requires matching Minnesota supply",
    )
    benefits = load(path, "benefits")
    with duckdb.connect(config={"threads": 1, "max_temp_directory_size": "0GB"}) as d:
        rows = d.execute(
            """select plan_id,county,name,network_name,additional_benefits,summary_sha,summary_url
   from read_parquet(?) where not premium_ready and additional_benefits<>existing_standard_terms""",
            [str(path / "evidence.parquet")],
        ).fetchall()
        links = d.execute(
            "select plan_id,source_url,source_sha,sbc_points_to_current_index,provider_search from read_parquet(?)",
            [str(path / "formulary_links.parquet")],
        ).fetchall()
    require(
        len(rows) == len({r[:2] for r in rows}) == 60
        and sum(r[4] for r in rows) == 45
        and len(links) == len(benefits) == 12
        and {r[0] for r in links} == {r[0] for r in rows} == benefits.keys(),
        "Aspirus coverage",
    )
    merge(db, path, meta, benefits, rows, links)


def merge(db, path, meta, benefits, rows, links):
    scope = db.execute("""select s.plan,s.county,s.name,o.name,s.standard_benefits from official_supply s
 join offering o using(state,plan,county) where s.state='MN' and s.plan like '19541MN%' and not s.premium_ready""").fetchall()
    require(
        {r[:4] for r in scope} == {r[:4] for r in rows},
        "Aspirus county, title or network mismatch",
    )
    existing = {r[:2]: r[4] for r in scope}
    sources = meta["source_urls"]
    with db:
        for pid, county, name, network, new, sha, url in rows:
            terms = benefits[pid]
            require(
                terms["name"] == name
                and terms["variant"] == "01"
                and terms["source"] == url
                and terms["sha256"] == sha == sources[url],
                "Aspirus benefit mismatch",
            )
            old = db.execute(
                "select terms from official_benefit where plan=?", (pid,)
            ).fetchone()
            if not new:
                require(existing[pid, county] and old, "Missing prior standard terms")
                standard = json.loads(old[0])
                require(
                    [
                        standard[k]
                        for k in (
                            "deductible",
                            "deductible_family",
                            "oop",
                            "oop_family",
                        )
                    ]
                    == terms["deductible"] + terms["maximum"],
                    "Standard limits disagree",
                )
                continue
            require(
                (not old or json.loads(old[0]) == terms)
                and (not existing[pid, county] or old),
                "Conflicting benefit evidence",
            )
            if not old:
                db.execute(
                    "insert into official_benefit values(?,?)", (pid, json.dumps(terms))
                )
            db.execute(
                "update official_supply set standard_benefits=1 where state='MN' and plan=? and county=?",
                (pid, county),
            )
            db.execute(
                "insert or ignore into contribution values('official_benefit_link',?,'discovery',?)",
                (pid + "/" + county, sha),
            )
        for pid, drug, digest, current, provider in links:
            require(sources[drug] == digest, "Aspirus drug list mismatch")
            for kind, label, url, status in [
                ("SBC", pid + "-01", benefits[pid]["source"], "verified base summary"),
                (
                    "directory",
                    "Aspirus Autograph Network",
                    provider,
                    "issuer search only",
                ),
                (
                    "formulary",
                    "2027 individual and small group",
                    drug,
                    "issuer drug list only"
                    if current
                    else "issuer drug list only, SBC points to different index",
                ),
            ]:
                db.execute(
                    """insert into official_resource select ?,?,?,?,? where not exists
       (select 1 from official_resource where plan=? and kind=? and url=?)""",
                    (pid, kind, label, url, status, pid, kind, url),
                )
        history = []
        for url, sha in sources.items():
            (file,) = [k for k, v in URLS.items() if v == url]
            at = datetime.fromtimestamp(
                meta["retrieval_dates_from_cache_mtime"][file], UTC
            )
            history.append(
                {
                    "url": url,
                    "at": at.isoformat(),
                    "sha": sha,
                    "detail": "Verified retained source, time from cache mtime",
                }
            )
        for url, detail in meta["failures"].items():
            history.append(
                {
                    "url": url,
                    "at": "2026-12-25",
                    "status": int(detail[-3:]),
                    "detail": detail,
                }
            )
        attempts(db, "aspirus", history)
        db.execute("replace into imported values('aspirus',?)", (str(path),))

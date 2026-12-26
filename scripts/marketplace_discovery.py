"""Private, resumable US disclosure discovery. No publication or route promotion."""

import argparse
import csv
import json
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from scripts.wa_storage import ROOT, data_directory, reservation

ARCHIVE = ROOT / "archive/catalog.sqlite"
DEST = ROOT / "reports/national-discovery"
REVIEW = os.environ.get("BP_REVIEW")
if REVIEW:
    if not re.fullmatch("review-[a-z0-9_]{8}", REVIEW):
        raise ValueError("Invalid review name")
    candidate = ROOT / "staging/national-coverage" / REVIEW
    inventory_file = candidate / "inventory.sqlite"
    if (
        inventory_file.resolve() != inventory_file
        or inventory_file.stat().st_nlink != 1
        or inventory_file.samefile(DEST / "inventory.sqlite")
    ):
        raise ValueError("Expected independent inventory backup")
    DEST = candidate


def category(status, error=""):
    error = (error or "").lower()
    if status in (401, 403, 407, 429, 451) or re.search(
        "access.denied|forbidden|captcha|robots.txt|rate limit", error
    ):
        return "access restriction"
    if status == 410 or re.search("stale|expired|superseded", error):
        return "stale source"
    if status == 404 or "no such file" in error or "missing file" in error:
        return "missing file"
    if status and not 200 <= status < 300:
        return "HTTP status"
    for pat, reason in [
        (
            "dns|name or service|name resolution|getaddrinfo|nodename|gaierror",
            "DNS failure",
        ),
        ("ssl|tls|certificate", "TLS failure"),
        ("timeout|timed out|deadline", "timeout"),
        ("match|ambiguous|no evidence|scope", "insufficient matching evidence"),
        ("html|json|zip|encoding|format|parse|checksum", "unsupported format"),
    ]:
        if re.search(pat, error):
            return reason
    # A socket reset with no HTTP response is not a timeout.
    return "transport error" if error else None


def clean(url):
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        return ""
    return u._replace(query="", fragment="").geturl()


def open_db(path):
    db = sqlite3.connect(path, timeout=30)
    db.executescript("""
    pragma journal_mode=wal;
    pragma temp_store=memory;
    create table if not exists imported(name primary key,version);
    create table if not exists attempts(origin,seq,url,stage,at,status,reason,detail,sha,bytes,seconds,primary key(origin,seq));
    create index if not exists by_url on attempts(url,at);
    create table if not exists routes(plan,url,basis,primary key(plan,url,basis)) without rowid;
    create index if not exists by_source on routes(url,plan);
    create table if not exists source(url,sha,primary key(url,sha)) without rowid;
    create index if not exists by_digest on source(sha);
    create table if not exists evidence(plan,sha,basis,primary key(plan,sha,basis)) without rowid;
    create table if not exists asset(sha primary key,path,bytes);
    create table if not exists clinician_unit(state,county,plan,network,code,role,modifier,basis,practices,clinicians,earliest,latest,primary key(state,county,plan,network,code,role,modifier,basis)) without rowid;
    create table if not exists offering(state,county,plan,issuer,carrier,network,name,basis,prior,services,negotiated,scoped,weight,denominator,primary key(state,plan,county)) without rowid;
    """)
    return db


def snapshot(
    db,
    report,
    inventory,
    mn=None,
    participation=None,
    il=None,
    ky=None,
    va=None,
    folders=None,
):
    with duckdb.connect(
        config={"threads": 3, "max_temp_directory_size": "0GB"}
    ) as analytics:
        catalog = analytics.execute(
            """select distinct state,year,plan_id,carrier,network,network_name,route_evidence from read_parquet(?)""",
            [str(inventory / "listings.parquet")],
        ).fetchall()
        rows = analytics.execute(
            """select a.state,a.county,a.plan_id,left(a.plan_id,5),a.carrier,
        a.network,b.network_name,a.evidence,b.status,a.local_services,a.negotiated_services,
        a.scoped_services,a.weight,a.denominator from read_parquet(?) a join read_parquet(?) b
        using(state,county,plan_id) where b.year=2027 and a.candidate""",
            [str(report / "measures.parquet"), str(inventory / "listings.parquet")],
        ).fetchall()
        units = report / "directory_units.parquet"
        verified = (
            analytics.execute(
                """select state,county,plan_id,network,code,role,modifier,basis,
            groups_local,clinicians,cast(earliest as varchar),cast(latest as varchar)
            from read_parquet(?)""",
                [str(units)],
            ).fetchall()
            if units.exists()
            else []
        )
    with db:
        db.execute("delete from clinician_unit")
        db.executemany(
            "insert into clinician_unit values(?,?,?,?,?,?,?,?,?,?,?,?)", verified
        )
        db.execute(
            "create table if not exists catalog(state,year,plan,carrier,network,name,basis)"
        )
        db.execute("delete from catalog")
        db.executemany("insert into catalog values(?,?,?,?,?,?,?)", catalog)
        db.execute("delete from offering")
        db.executemany("insert into offering values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        if (
            db.execute("select count(distinct state) from catalog").fetchone()[0] != 51
            or len(rows) != 124887
        ):
            raise ValueError("Incomplete national inventory")
        from scripts.marketplace_extensions import extend

        with duckdb.connect(
            config={"threads": 3, "max_temp_directory_size": "0GB"}
        ) as overlay:
            extend(db, overlay, report, mn, participation, il, ky, va, folders)
        db.execute("replace into imported values('score',?)", (str(report),))


def history(db, archive=ARCHIVE):
    version = str((archive.stat().st_mtime_ns, archive.stat().st_size))
    if archive.with_name(archive.name + "-wal").exists():
        raise ValueError("Require quiescent archive")
    if db.execute(
        "select 1 from imported where name='archive' and version=?", (version,)
    ).fetchone():
        return
    a = sqlite3.connect(archive.as_uri() + "?immutable=1&mode=ro", uri=True)
    with db:
        for kind, sql in [
            (
                "probe",
                "select rowid,url,kind,measured_at,http,error,null,bytes,null from files where measured_at is not null or error is not null or http is not null",
            ),
            (
                "fetch",
                "select rowid,url,kind,fetched_at,http,error,sha256,bytes,seconds from fetches",
            ),
            (
                "index",
                "select rowid,url,'parse',parsed_at,null,error,sha256,null,null from indexes",
            ),
        ]:
            for seq, url, stage, at, status, error, sha, size, elapsed in a.execute(
                sql
            ):
                url = clean(url)
                if not url:
                    continue
                db.execute(
                    "insert or replace into attempts values(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        kind,
                        seq,
                        url,
                        stage,
                        at,
                        status,
                        category(status, error),
                        re.sub(r"https?://\S+", "[url]", error or "")[:250],
                        sha,
                        size,
                        elapsed,
                    ),
                )
                if sha:
                    db.execute("insert or ignore into source values(?,?)", (url, sha))
        db.executemany(
            "replace into asset values(?,?,?)",
            a.execute("select sha256,path,stored_bytes from blobs"),
        )
        db.execute("drop table if exists insurer_index")
        db.execute("create table insurer_index(url,sha,issuers,entity,updated)")
        db.executemany(
            "insert into insurer_index values(?,?,?,?,?)",
            (
                (clean(u), *r)
                for u, *r in a.execute(
                    "select url,sha256,issuers,reporting_entity,last_updated_on from indexes"
                )
            ),
        )
    print("Archive attempts loaded", flush=True)
    plans = {p for (p,) in db.execute("select distinct plan from offering")}
    products = {p[:10] for p in plans}
    entries = {}
    for (
        sha,
        sid,
        p,
    ) in a.execute("""select index_sha,sid,plan_id from plans where length(plan_id) in (10,14)
        and lower(plan_id_type)='hios' and lower(market)='individual'"""):
        if p in plans or p in products:
            entries.setdefault((sha, sid), set()).add(p)
    print("Individual structures", len(entries), flush=True)
    with db:
        db.execute("drop table if exists disclosure")
        db.execute(
            "create table disclosure(id,url,sha,sid,primary key(id,url,sha,sid)) without rowid"
        )
        # Scan the large read-only link table once. Preserve the original structure key.
        a.execute(
            "create temp table selected(sha text,sid integer,primary key(sha,sid)) without rowid"
        )
        a.executemany("insert into selected values(?,?)", entries)
        for (
            sha,
            sid,
            url,
        ) in a.execute("""select index_sha,l.sid,url from links l cross join selected s
        on s.sha=l.index_sha and s.sid=l.sid where kind='in_network'"""):
            url = clean(url)
            db.executemany(
                "insert or ignore into disclosure values(?,?,?,?)",
                ((p, url, sha, sid) for p in entries[sha, sid]),
            )
        if version != str((archive.stat().st_mtime_ns, archive.stat().st_size)):
            raise ValueError("Archive changed during read")
        db.execute("replace into imported values('archive',?)", (version,))
    a.close()
    print(
        "Disclosure links",
        db.execute("select count(*) from disclosure").fetchone(),
        flush=True,
    )


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def seed(db, build):
    from scripts.marketplace_product import REVIEWS

    db.executescript("""
    create table if not exists filing(state,plan,carrier,name,months,pricing,submission);
    create table if not exists lead(plan,url,reason,primary key(plan,url)) without rowid;
    create table if not exists review(sha,finding,warnings,format,primary key(sha));
    """)
    with db:
        db.execute("delete from filing")
        db.executemany(
            "insert into filing values(?,?,?,?,?,?,?)",
            (
                (
                    r["state"],
                    r["hios_id"],
                    r["company"],
                    r["name"],
                    int(r["projected_member_months"]),
                    r["pricing"],
                    r["submission"],
                )
                for r in records(build / "parity20/filings-2027.csv")
            ),
        )
        db.executemany(
            "insert or ignore into source values(?,?)",
            (
                (clean(r["source_without_query"]), r["sha256"])
                for r in records(build / "pricecheck19/sources.csv")
            ),
        )
        meta = json.loads((build / "pricecheck19/meta.json").read_bytes())
        db.executemany(
            "insert or ignore into evidence values(?,?,?)",
            ((p, d, r[3]) for p, r in meta.items() for d in r[6]),
        )
        db.executemany(
            "insert or ignore into evidence values(?,?,?)",
            (
                (r["hios_id"], r["sha256"], r["basis"])
                for r in records(build / "expansion/route-files.csv")
            ),
        )
        for r in REVIEWS.values():
            for product in r.products:
                db.execute(
                    "insert or ignore into evidence select distinct plan,?,'product lead' from offering where substr(plan,1,10)=?",
                    (r.digest, product),
                )
        for file in ("pricecheck19/rates", "expansion/source-files"):
            for r in records(build / (file + ".csv")):
                db.execute(
                    "replace into review values(?,?,?,?)",
                    (r["sha256"], r["finding"], r["warnings"], r["stream_check"]),
                )
                if r["path"]:
                    db.execute(
                        "insert or ignore into asset values(?,?,?)",
                        (r["sha256"], r["path"], int(r["stored_bytes"] or 0)),
                    )
        for r in records(build / "resolve19/plans.csv"):
            url = clean(r["source_or_lead"].split("|")[0])
            if url:
                db.execute(
                    "replace into lead values(?,?,?)", (r["plan_id"], url, r["finding"])
                )
        for r in records(build / "resolve19/files.csv"):
            if r["category"] not in ("vision", "dental"):
                db.executemany(
                    "insert or ignore into routes values(?,?,?)",
                    (
                        (p, clean(r["url_without_signature"]), r["category"])
                        for p in r["plan_ids"].split("|")
                    ),
                )
        for file in [
            build / "find19/unresolved.csv",
            build / "resolve19/retry.csv",
            build / "resolve19/refresh.csv",
            *sorted((build / "expansion").glob("*.csv")),
        ]:
            with file.open(encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                if not (
                    "http" in reader.fieldnames
                    or {"source", "status", "sha256"} <= set(reader.fieldnames)
                ):
                    continue
                for seq, r in enumerate(reader):
                    url = clean(
                        r.get("url_without_signature")
                        or r.get("source")
                        or r.get("url")
                        or ""
                    )
                    if not url:
                        continue
                    raw = r.get("http") or r.get("status") or ""
                    status = int(raw) if raw.isdigit() else None
                    sha = r.get("sha256")
                    why = category(status, "" if sha or status else raw)
                    db.execute(
                        "replace into attempts values(?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            str(file.relative_to(build)),
                            seq,
                            url,
                            "legacy",
                            None,
                            status,
                            why,
                            raw[:100],
                            sha,
                            r.get("bytes"),
                            None,
                        ),
                    )
                    if sha:
                        db.execute(
                            "insert or ignore into source values(?,?)", (url, sha)
                        )
        # Avoid multiplying shared digests by all publisher aliases. A digest
        # can occur in 80+ files. Materialize only URLs with failed attempts.
        db.execute("""insert or ignore into routes select plan,url,basis from evidence join source using(sha)
            where url in (select url from attempts where reason is not null)""")
        db.execute(
            "insert or ignore into routes select plan,url,'issuer lead' from lead"
        )
        db.execute(
            "insert or ignore into routes select id,url,'index ID' from disclosure where length(id)=14"
        )
        db.execute("""insert or ignore into routes select plan,url,'index product' from disclosure join
        (select distinct plan,substr(plan,1,10) as product from filing union select distinct plan,substr(plan,1,10) from offering)
        on id=product""")
    print(
        "Route inventory",
        db.execute("select count(*) from routes").fetchone(),
        flush=True,
    )


def hold_unverified_admissions(db):
    """Keep inherited NPI-only routes out of coverage until biller review."""
    db.execute("delete from admission_hold")
    db.execute("""insert into admission_hold
        select *, 'unverified billing organization' from hospital_unit""")
    db.execute("update facility set route=null,routed=0 where routed")
    db.execute("delete from hospital_unit")


def corroboration(db, folder, links):
    from scripts.national_release import hashfile

    with db:
        db.execute("""create table if not exists facility(state,county,plan,npi,code,cents,sha,
            tier,updated,route,directory_sha,basket,routed)""")
        db.execute("""create table if not exists hospital_unit(state,county,plan,network,code,sha,
            basket,prior,primary key(state,county,plan,network,code,sha)) without rowid""")
        db.execute("""create table if not exists admission_hold as
            select *,cast(null as text) reason from hospital_unit where 0""")
        if not folder or not links:
            if folder or links:
                raise ValueError("Supply both the directory and route reports")
            if db.execute("select 1 from hospital_unit limit 1").fetchone():
                raise ValueError(
                    "Replay existing admissions with directory and route inputs"
                )
            return
        audit = json.loads((folder / "audit.json").read_bytes())
        paths = []
        for state, r in audit.items():
            path = folder / (state + ".parquet")
            if hashfile(path) != r["file"]:
                raise ValueError("Changed facility file")
            paths.append(str(path))
        offers = links / "offerings.parquet"
        if (
            hashfile(offers)
            != json.loads((links / "audit.json").read_bytes())["files"][offers.name]
        ):
            raise ValueError("Changed hospital routes")
        with duckdb.connect(
            config={"threads": 2, "max_temp_directory_size": "0GB"}
        ) as analytics:
            db.execute("delete from facility")
            db.execute("delete from hospital_unit")
            db.executemany(
                "insert into hospital_unit values(?,?,?,?,?,?,?,?)",
                analytics.execute(
                    """select state,county,plan_id,network,code,sha,basket_unit,prior from read_parquet(?)""",
                    [str(offers)],
                ).fetchall(),
            )
            db.executemany(
                "insert into facility values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                analytics.execute(
                    """select state,county,plan_id,npi,code,cents,sha,tier,last_updated_on::varchar,route,directory_sha,
                    basket_unit,coalesce(routed,false) from read_parquet(?)""",
                    [paths],
                ).fetchall(),
            )
        if db.execute("""select 1 from facility f left join offering o using(state,county,plan)
            left join hospital_unit h on f.state=h.state and f.county=h.county and f.plan=h.plan
            and h.code=f.code and h.sha=f.sha and h.network=f.route and h.basket=f.basket
            where o.plan is null or (f.routed and (o.network is not f.route or h.code is null)) limit 1""").fetchone():
            raise ValueError("Route or inventory conflict")
        hold_unverified_admissions(db)
        db.executemany(
            "replace into imported values(?,?)",
            [("facilities", str(folder)), ("admissions", str(links))],
        )


def replay_key(args):
    # Reuse only an identical, completed, private replay with the same gates.
    import hashlib

    from scripts.marketplace_registry import load_rules

    signature = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        signature.update(path.name.encode())
        signature.update(hashlib.sha256(path.read_bytes()).digest())
    signature.update(load_rules(args.rules)["sha256"].encode())
    invocation = {
        k: v
        for k, v in vars(args).items()
        if k
        not in {
            "incremental",
            "workers",
            "limit",
            "triage_limit",
            "public_pages",
            "discover_leads",
        }
    }
    signature.update(json.dumps(invocation, default=str, sort_keys=True).encode())

    # Snapshot package contents by file identity and change time. Revalidate
    # through the full importers if any package member or manifest changes.
    def pin(value):
        if isinstance(value, (list, tuple)):
            for item in value:
                pin(item)
        elif isinstance(value, (str, Path)):
            value = Path(value)
            members = sorted(value.rglob("*")) if value.is_dir() else [value]
            for path in members:
                st = path.stat()
                signature.update(
                    json.dumps(
                        [str(path), st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns]
                    ).encode()
                )

    for field, value in invocation.items():
        if field == "market":
            for _, folder in value or []:
                pin(folder)
        elif field == "build":
            for rel in ("repair19/repairs.csv", "resolve19/files.csv"):
                pin(value / rel)
        else:
            pin(value)
    return signature.hexdigest()


def start_review(db, directory):
    """An interrupted candidate can never look like its completed parent."""
    from scripts.marketplace_resume import checkpoint

    report, inputs = checkpoint(db, directory)
    parent = json.loads((directory / "parent.json").read_bytes())
    if parent["generated_at"] != report["generated_at"]:
        raise ValueError("Use an untouched fork")
    with db:
        db.execute(
            "replace into imported values('review_nonce',?)", (os.urandom(16).hex(),)
        )
    return inputs


def main():
    p = argparse.ArgumentParser()
    for arg in ("report", "inventory", "build"):
        p.add_argument(arg, type=Path)
    p.add_argument("--limit", type=int, default=5000)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--incremental", action="store_true")
    p.add_argument("--workers", type=int)
    p.add_argument("--rules", type=Path)
    p.add_argument("--triage-limit", type=int, default=0)
    p.add_argument("--public-pages", action="store_true")
    p.add_argument("--discover-leads", action="store_true")
    p.add_argument("--facilities", type=Path)
    p.add_argument("--links", type=Path)
    p.add_argument("--billing-ranges", type=Path)
    p.add_argument("--minnesota", type=Path)
    p.add_argument("--participation", type=Path)
    p.add_argument("--blue-routes", type=Path)
    p.add_argument("--il-areas", type=Path)
    p.add_argument("--il-routes", type=Path)
    p.add_argument("--ne-admissions", type=Path)
    p.add_argument("--al-admissions", type=Path)
    p.add_argument("--cdphp", type=Path)
    p.add_argument("--ga-discovery", type=Path)
    p.add_argument("--nv-identity", type=Path)
    p.add_argument("--nj-identity", type=Path)
    p.add_argument("--nj-hospitals", type=Path)
    p.add_argument("--premium-libraries", nargs="+", type=Path)
    p.add_argument("--nd-office", type=Path)
    p.add_argument("--supplements", nargs="+", type=Path)
    p.add_argument("--limited-libraries", nargs="+", type=Path)
    p.add_argument("--me-exchange", type=Path)
    p.add_argument("--blue-designs", type=Path)
    p.add_argument("--medical-gzip", type=Path)
    p.add_argument("--ct-benchmark", type=Path)
    p.add_argument("--ct-individual", type=Path)
    p.add_argument("--ma-individual", type=Path)
    p.add_argument("--aspirus", type=Path)
    p.add_argument("--ky-documents", type=Path)
    p.add_argument("--perry", type=Path)
    p.add_argument("--additional", nargs=2)
    p.add_argument("--enrich", nargs=4)
    p.add_argument("--controls", nargs=3)
    p.add_argument("--handoff", nargs=2)
    p.add_argument("--settings", type=Path)
    p.add_argument("--market", nargs=2, action="append")
    p.add_argument("--kentucky", type=Path)
    p.add_argument("--virginia", type=Path)
    p.add_argument("--illinois-designs", type=Path)
    args = p.parse_args()
    if (
        args.participation
        and (args.participation / "manifest.json").is_file()
        and not REVIEW
    ) and "overlap_review" in json.loads(
        (args.participation / "manifest.json").read_bytes()
    ):
        raise ValueError("Screened replay requires an isolated candidate backup")
    if (
        args.incremental or args.public_pages or args.triage_limit or args.rules
    ) and not REVIEW:
        p.error("Use a fresh private review fork for accelerated discovery")
    with reservation(12_000_000_000):
        if REVIEW:
            parent = json.loads((DEST / "parent.json").read_bytes())
            current = json.loads((DEST / "progress.json").read_bytes())
            if parent["generated_at"] != current["generated_at"]:
                raise ValueError("Cannot write to a completed checkpoint")
        db = open_db(data_directory(DEST) / "inventory.sqlite")
        import hashlib

        from scripts import marketplace_rate_overlap as overlap
        from scripts.marketplace_registry import apply_registry

        key = replay_key(args)
        inputs = start_review(db, DEST) if REVIEW else {}
        can_skip_replays = (
            args.incremental
            and args.resume
            and not args.public_pages
            and inputs.get("validated_replay") == key
            and "regional_proof" in inputs
            and db.execute(
                "select 1 from sqlite_master where type='view' and name='canonical_offering'"
            ).fetchone()
            is not None
        )
        print("Replay mode:", "incremental" if can_skip_replays else "full", flush=True)
        if can_skip_replays:
            db.execute(
                "create temp table regional_verified as select * from regional_proof"
            )
            db.execute(
                "create unique index regional_replay on regional_verified(plan,county,network,sha)"
            )
        if not can_skip_replays:
            snapshot(
                db,
                args.report,
                args.inventory,
                args.minnesota,
                overlap.parent(args.participation),
                args.illinois_designs,
                args.kentucky,
                args.virginia,
                args.market,
            )
        if not can_skip_replays:
            from scripts.marketplace_handoff import import_review

            import_review(db, args.handoff)
            from scripts.marketplace_issuer_areas import integrate

            integrate(db, args.controls)
            from scripts.marketplace_enrich import enrich

            enrich(db, args.enrich)
            from scripts.marketplace_additional import augment

            augment(db, args.additional)
            from scripts.marketplace_aspirus import apply as include_aspirus
            from scripts.marketplace_blue_designs import apply as include_blue_designs
            from scripts.marketplace_cdphp import apply as include_cdphp
            from scripts.marketplace_ct_benchmark import apply as include_ct_benchmark
            from scripts.marketplace_il_areas import apply as include_il_areas
            from scripts.marketplace_il_routes import apply as include_il_routes
            from scripts.marketplace_ky_documents import apply as include_ky_documents
            from scripts.marketplace_nj_identity import apply as include_nj_identity
            from scripts.marketplace_nv_identity import apply as include_nv_identity

            include_il_areas(db, args.il_areas)
            include_il_routes(db, args.il_routes)
            include_cdphp(db, args.cdphp)
            from scripts.marketplace_premium_libraries import (
                NY_REVIEW,
                new_york_counties,
                supplements,
            )
            from scripts.national_release import hashfile as package_hash

            saved = db.execute(
                "select version from imported where name='supplements'"
            ).fetchone()
            extra = args.supplements or (
                list(map(Path, json.loads(saved[0]))) if saved else []
            )
            for folder in extra:
                if package_hash(folder / "manifest.json") == NY_REVIEW:
                    with db:
                        new_york_counties(db, folder)
            from scripts.marketplace_premium_libraries import exclude_lancaster

            if db.execute(
                "select 1 from offering where state='PA' and issuer='45127'"
            ).fetchone():
                exclude_lancaster(db)
            include_nv_identity(db, args.nv_identity)
            include_nj_identity(db, args.nj_identity)
            from scripts.marketplace_nj_hospitals import apply as nj_hospitals

            nj_hospitals(db, args.nj_hospitals)
            include_blue_designs(db, args.blue_designs)
            from scripts.marketplace_blue_routes import apply as include_blue_routes

            include_blue_routes(db, args.blue_routes)
            include_ct_benchmark(db, args.ct_benchmark)
            from scripts.marketplace_ct_individual import apply as ct_individual

            ct_individual(db, args.ct_individual)
            from scripts.marketplace_ma_individual import apply as ma_individual

            ma_individual(db, args.ma_individual)
            include_aspirus(db, args.aspirus)
            include_ky_documents(db, args.ky_documents)
            from scripts.marketplace_ky_anthem_benefits import apply as include_pathway

            include_pathway(db)
            from scripts.marketplace_perry import apply as include_perry

            include_perry(db, args.perry)
            from scripts.marketplace_ambetter_evidence import apply as include_ambetter
            from scripts.national_verify import require

            include_ambetter(db)
            from scripts.marketplace_product_routes import apply as include_regional

            include_regional(db)
            from scripts.marketplace_il_remaining import apply as include_il_remaining

            include_il_remaining(db)
            from scripts.marketplace_medical_gzip import apply as include_gzip

            include_gzip(db, args.medical_gzip)
            from scripts.marketplace_nd_office import attach as nd_office

            with db:
                nd_office(db, args.nd_office)
            require(
                not db.execute("""select 1 from product_unit v left join offering o using(state,county,plan,network)
              where o.plan is null or (o.basis is not 'network-name match' and not
                ((o.state='GA' and o.issuer='70893' and o.plan!='70893GA0030076' and o.network='e0ef1e2732d782110b2d' and o.basis is 'inferred product match' and exists(select 1 from regional_verified g where g.plan=v.plan and g.county=v.county and g.network=v.network and g.sha=v.sha))
                or (((o.state='ND' and o.issuer='37160' and o.plan like '37160ND241%' and o.network='37160:NDN001:2027' and exists(select 1 from imported where name='nd_office')) or (o.state in ('KY','NV','NJ','PA','VA') and o.network=o.issuer||':'||o.state||'N001:2027')
                 or (o.state='IL' and ((o.issuer='27833' and o.network='27833:ILN001:2027')
                 or (o.issuer='11574' and o.network in ('11574:ILN001:2027','11574:ILN002:2027')))
                 and exists(select 1 from regional_verified g where g.plan=v.plan and g.county=v.county and g.network=v.network and g.sha=v.sha)))
                 and o.basis is 'inferred product match' and exists(select 1 from supply_route r where r.plan=v.plan and r.county=v.county and r.network=v.network and r.sha=v.sha)))) limit 1""").fetchone(),
                "Unsupported product",
            )
            from scripts.marketplace_aliases import joint
            from scripts.marketplace_aliases import refresh as refresh_aliases

            with db:
                refresh_aliases(db)
                joint(db, args.ga_discovery)
            from scripts.marketplace_library_receipts import (
                inventory as library_receipts,
            )
            from scripts.marketplace_me_exchange import apply as me_exchange
            from scripts.marketplace_premium_libraries import apply as libraries
            from scripts.marketplace_premium_libraries import limited
            from scripts.wa_storage import ROOT as storage_root

            with db:
                library_receipts(db, storage_root / "raw/national-coverage")
            libraries(db, args.premium_libraries)
            limited(db, args.limited_libraries)
            if extra:
                with db:
                    supplements(db, extra)
            from scripts.marketplace_library_receipts import (
                additional as extra_receipts,
            )

            with db:
                extra_receipts(db, storage_root)
            me_exchange(db, args.me_exchange)
            corroboration(db, args.facilities, args.links)
            if not args.resume:
                history(db)
                seed(db, args.build)
            with db:
                db.execute(
                    "create table if not exists repair(sha primary key, decision)"
                )
                db.executemany(
                    "replace into repair values(?,?)",
                    (
                        (r["sha256"], r["decision"])
                        for r in records(args.build / "repair19/repairs.csv")
                    ),
                )
                db.execute("delete from routes where url=''")
                db.execute("delete from source where url=''")
                db.execute("delete from attempts where url=''")
                db.execute(
                    "create table if not exists classification(url primary key,category,finding)"
                )
                db.executemany(
                    "replace into classification values(?,?,?)",
                    (
                        (clean(r["url_without_signature"]), r["category"], r["finding"])
                        for r in records(args.build / "resolve19/files.csv")
                    ),
                )
        from scripts.marketplace_pages import quarantine_legacy, replay

        quarantine_legacy(db)
        from scripts.marketplace_workers import backlog, rank, report, work

        replay(db)
        if not can_skip_replays:
            from scripts.marketplace_hospital_products import apply as include_hospitals
            from scripts.marketplace_listing_quality import settings

            settings(db, args.settings)
            include_hospitals(db, args.ne_admissions)
            from scripts.marketplace_hospital_products import alabama

            alabama(db, args.al_admissions)
            if args.links:
                from scripts.marketplace_maternity_bind import (
                    apply as include_tn_maternity,
                )

                include_tn_maternity(db)
                from scripts.marketplace_maternity_ok import apply_ok

                apply_ok(db)
            from scripts.marketplace_va_remaining import apply as include_va_remaining

            include_va_remaining(db)
            from scripts.marketplace_va_sentara import apply as sentara

            sentara(db)
            from scripts.marketplace_va_anthem_benefits import (
                apply as include_va_anthem,
            )

            include_va_anthem(db)
            from scripts.marketplace_va_kaiser_benefits import (
                apply as include_va_kaiser,
            )

            include_va_kaiser(db)
            if REVIEW:
                from scripts.marketplace_co_rmhp import apply as colorado_designs

                colorado_designs(db)
            overlap.apply(db, args.participation)
            if REVIEW:
                from scripts.marketplace_la_market_scope import apply as hold_la
                from scripts.marketplace_market_scope import hold_avmed
                from scripts.marketplace_oscar_ga_hold import apply as hold_georgia
                from scripts.marketplace_variant_scope import apply as hold_variants

                hold_georgia(db)
                hold_avmed(db)
                hold_la(db)
                hold_variants(db)
                from scripts.marketplace_variant_only import apply as hold_nonstandard

                hold_nonstandard(db)
        regional_hash = hashlib.sha256()
        for row in db.execute(
            "select plan,county,network,sha from regional_verified order by 1,2,3,4"
        ):
            regional_hash.update(json.dumps(row).encode())
        if can_skip_replays and regional_hash.hexdigest() != inputs.get(
            "regional_proof"
        ):
            raise ValueError("Changed regional evidence")
        apply_registry(db, args.rules)
        if not can_skip_replays:
            db.execute("drop table if exists regional_proof")
            db.execute("create table regional_proof as select * from regional_verified")
            db.execute(
                "replace into imported values('regional_proof',?)",
                (regional_hash.hexdigest(),),
            )
        db.execute("replace into imported values('validated_replay',?)", (key,))
        rank(db)
        backlog(db)
        if args.public_pages:
            from scripts.marketplace_cached_pages import replay_cached

            print("Retained pages", replay_cached(db, args.build), flush=True)
            from concurrent.futures import ThreadPoolExecutor

            from scripts.marketplace_pages import discover

            def scan():
                with sqlite3.connect(DEST / "inventory.sqlite", timeout=30) as reader:
                    discover(
                        reader,
                        include_leads=args.discover_leads,
                        fetch_indexes=args.discover_leads,
                    )

            with ThreadPoolExecutor(max_workers=1) as web:
                pages = web.submit(scan)
                stats = work(db, args.build, args.limit, workers=args.workers)
                pages.result()
            replay(db)
            rank(db)
        else:
            stats = work(db, args.build, args.limit, workers=args.workers)
        if args.triage_limit > 0:
            from scripts.marketplace_triage import triage_backlog

            triage_backlog(
                db,
                limit=args.triage_limit,
                max_workers=args.workers or 6,
                out_dir=DEST,
            )
        backlog(db)
        if args.billing_ranges:
            from scripts.marketplace_billing_leads import run

            run(args.billing_ranges, db)
        if replay_key(args) != key:
            raise ValueError("Replay inputs changed during processing")
        report(db, stats)
        db.close()


if __name__ == "__main__":
    main()

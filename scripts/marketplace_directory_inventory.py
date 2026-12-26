"""Pinned parity20 directory metadata for private reviews only.

Records are historical catalog observations. No payload is opened, no digest
is independently reverified here and no price or participation is inferred.
"""

import csv
import hashlib
import io
import json
import re
from pathlib import Path

from scripts.marketplace_discovery import category, clean
from scripts.marketplace_oscar_ga_hold import isolated
from scripts.national_verify import require
from scripts.wa_storage import ROOT

CATALOG = Path("/home/timothycrosley/Projects/benefitpredict/build/parity20")
PINS = {
    "manifest.csv": "d326fc2827437f6463ce01f93e14425ddf768daead1cace866d9ff88b4e51701",
    "directory-checks.csv": "ca5e3140ed3e2489240adaf00d63ddc81ad98bd719f9559354ee0429d22aa527",
    "verified.jsonl": "0ab6c7185428afddee8afa36e7ae1db2e8761f63abd1ecd88ce27963082d5f2c",
    "second.jsonl": "0ad280adf2c54f3870ee926e3f7199a23c04d6641d1f9a90038321788b221f87",
    "tail.jsonl": "c00e568f249033944e0a3b89e164fba13d6457530db27eab7306af53932957d5",
    "retryresults.jsonl": "464f0382dd789e8a60f21b696ad6faf097579a3c70d0dcf8e4e7a0990939c5b9",
}


def metadata(name):
    path = CATALOG / name
    with path.open("rb") as f:
        data = f.read(6_000_001)
    require(
        len(data) <= 6_000_000 and hashlib.sha256(data).hexdigest() == PINS[name],
        "Directory metadata drift: " + name,
    )
    return io.StringIO(data.decode("utf-8-sig"), newline="")


def failure(status, raw, check):
    if status is not None:
        return category(status)
    if raw.startswith("RemoteProtocolError"):
        return "transport error"
    if check == "empty response":
        return "missing file"
    if check in ("specialty only, excluded", "missing eligible plan links"):
        return "insufficient matching evidence"
    if check != "ok":
        return "unsupported format"
    return None


def rows():
    checks = {r["file"]: r for r in csv.DictReader(metadata("directory-checks.csv"))}
    validated = {}
    # Same precedence as the original parity20 finish.py, including retries.
    for name in ("verified", "second", "tail", "retryresults"):
        for line in metadata(name + ".jsonl"):
            path, kind, total, eligible, ids, result = json.loads(line)
            if path.startswith(str(ROOT / "raw/parity20") + "/"):
                validated[path] = (kind, total, eligible, ids, result)
    files = []
    leads = []
    for r in csv.DictReader(metadata("manifest.csv")):
        if r["batch"] not in ("directory", "extra-directory"):
            continue
        name = r["name"]
        url = clean(r["source"])
        require(
            re.fullmatch(
                r"(provider|clinicians|plan|rx|drug|pharmacies)-[0-9a-f]{16}", name
            )
            and url.startswith("https://"),
            "Invalid directory identity",
        )
        kind = name.split("-")[0]
        if kind == "drug":
            kind = "rx"
        path = r["path"] or None
        sha = r["sha256"] or None
        size = int(r["bytes"]) if r["bytes"] else None
        raw = r["status"]
        status = int(raw) if raw.isdigit() else None
        reason = failure(status, raw, r["check"])
        total = eligible = pairs = None
        if path:
            require(
                path == str(ROOT / "raw/parity20" / name)
                and re.fullmatch("[a-f0-9]{64}", sha or "")
                and size is not None
                and size >= 0,
                "Invalid directory artifact",
            )
            k, total, eligible, ids, result = validated[path]
            check = checks[path]
            pairs = len(ids)
            require(
                k == kind == check["kind"]
                and result == check["check"]
                and (total, eligible, pairs)
                == tuple(
                    int(check[f]) for f in ("records", "eligible", "year_id_pairs")
                ),
                "Directory check mismatch",
            )
            if not reason:
                require(
                    result == "ok"
                    and size > 0
                    and eligible > 0
                    and pairs > 0
                    and len(set(ids)) == pairs,
                    "Unsupported successful directory",
                )
                for pair in ids:
                    require(
                        re.fullmatch(r"202[67]:[0-9]{5}[A-Z]{2}[0-9]{7}", pair),
                        "Unexpected directory plan identity",
                    )
                    year, plan = pair.split(":")
                    leads.append((name, int(year), plan, plan[:5], plan[5:7]))
        else:
            require(
                sha is None and size is None and reason, "Incomplete directory artifact"
            )
        # Legacy rows do not record a retrieval date. File mtime is not a receipt.
        files.append(
            (
                name,
                r["batch"],
                kind,
                url,
                path,
                sha,
                size,
                None,
                status,
                raw,
                r["check"],
                reason,
                total,
                eligible,
                pairs,
            )
        )
    return files, leads


def apply(db):
    """Refresh isolated metadata tables atomically, preserving outer transactions."""
    isolated(db)
    files, leads = rows()
    q = db.execute
    q("savepoint directory_catalog")
    try:
        q(
            """create table if not exists directory_input(name text primary key,sha256 text) without rowid"""
        )
        q("""create table if not exists directory_file(
        name text primary key,batch text,kind text,url text,path text,declared_sha text,bytes integer,
        retrieved_at text,status integer,legacy_status text,legacy_check text,reason text,
        records integer,eligible integer,year_id_pairs integer) without rowid""")
        q("""create table if not exists directory_lead(
        name text,year integer,plan text,issuer text,state text,primary key(name,year,plan),
        foreign key(name) references directory_file(name)) without rowid""")
        q(
            "create index if not exists directory_plan on directory_lead(state,year,plan)"
        )
        q("create index if not exists directory_digest on directory_file(declared_sha)")
        for table in ("directory_lead", "directory_file", "directory_input"):
            q(f"delete from {table}")
        db.executemany("insert into directory_input values(?,?)", PINS.items())
        db.executemany(
            "insert into directory_file values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", files
        )
        db.executemany("insert into directory_lead values(?,?,?,?,?)", leads)
        cur = q("""select count(*) files,count(distinct url) endpoints,count(path) retained,
        count(distinct declared_sha) digests,sum(reason is null) passed_metadata,
        sum(retrieved_at is null) undated,sum(status is null) unknown_http,
        (select count(*) from directory_lead) plan_year_links,
        (select count(distinct plan) from directory_lead where year=2027) plans_2027,
        (select count(distinct issuer) from directory_lead where year=2027) issuers_2027
        from directory_file""")
        summary = dict(zip([col[0] for col in cur.description], cur.fetchone()))
        summary["holds"] = dict(
            q(
                "select reason,count(*) from directory_file where reason is not null group by reason"
            )
        )
        summary["coverage_credit"] = 0
        q("release directory_catalog")
        return summary
    except BaseException:
        q("rollback to directory_catalog")
        q("release directory_catalog")
        raise

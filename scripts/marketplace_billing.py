"""Recover medical rosters with an explicit organization NPI as billing identifier."""

import argparse
import csv
import json
import re
import sqlite3
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from scripts.marketplace_basket import basket
from scripts.marketplace_continuity import INDEXES, base_id
from scripts.national_prices import CODES
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

READER = ROOT / "cache/national-coverage/billing-reader/release/benefitpredict-ingest"
DAY = "2026-12-01"
WELLPOINT = {
    "TX": (
        "47501",
        "JBLXMED0001",
        "dfc1e78d4cb56147cc89fa7effea80d5ef865128cc9bf489f11515c2f7429d7d",
    ),
    "FL": (
        "44228",
        "JBMEMED0001",
        "c10053f2bc23d6ae79ed1a85ac057ce26cd74c42ebf6faad74eca403ab5e40a3",
    ),
    "MD": (
        "72545",
        "JBLTMED0001",
        "bcfbedde3b6bdaef11b4dc1e7246e028e9283bf42d50f1192e232d22e8784a86",
    ),
}


GA_DIGEST = "b8d984b9922f285daea50157ab30bba53fc80995ec2bd60ecbd5968a5147323d"
MARKETS = (*WELLPOINT, "GA")


def medical_route(state):
    if state != "GA":
        return wellpoint(state)
    # Use the retained plan/structure links from the eleven GB Anthem index.
    sha = "67b414c8b950d64ebd2f7a595e1089e5f3c5316a3c7d848590fc0f249f96c755"
    base = "https://antm-pt-prod-dataz-nogbd-nophi-us-east1.s3.amazonaws.com/anthem/"
    url = base + "GA_JBNKMED0001.json.gz"
    index = base + DAY + "_anthem_index.json.gz"
    path = ROOT / "reports/national-discovery/inventory.sqlite"
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        ids = db.execute(
            """select distinct d.id from disclosure d join insurer_index i on i.sha=d.sha
            join source s on s.url=d.url join offering o on o.plan=d.id
            where d.url=? and d.sha=? and i.url=? and i.updated=? and s.sha=? and o.issuer='45334'
            and o.state='GA' and o.basis='exact' and o.name like 'Blue Value Individual Network HMO and %'
            order by d.id""",
            (url, sha, index, DAY, GA_DIGEST),
        ).fetchall()
    finally:
        db.close()
    require(len(ids) == 8, "Georgia index and network crosswalk")
    return {
        "state": state,
        "digest": GA_DIGEST,
        "index": index,
        "index_sha": sha,
        "source": url,
        "plans": [r[0] for r in ids],
        "network": "GA Blue Value HIX Individual Network",
        "entity": "Anthem Blue Cross and Blue Shield Georgia",
    }


def wellpoint(state):
    issuer, network, digest = WELLPOINT[state]
    [(url, idx)] = [(u, h) for u, h in INDEXES.items() if "/wellpoint/" in u]
    path = ROOT / "cache/national-coverage" / (idx + ".json")
    require(hashfile(path) == idx, "Index digest")
    index = json.loads(path.read_bytes())
    require(
        index["last_updated_on"] == DAY
        and index["reporting_entity_name"] == "Wellpoint",
        "Index month or entity",
    )
    base = url.rsplit("/", 1)[0] + "/"
    medical = base + state + "_" + network + ".json.gz"
    other = {
        base + DAY + "_wellpoint-" + x + "_in-network-rates.json.gz"
        for x in ("vision", "dental", "medsurg")
    }
    ids = set()
    for row in index["reporting_structure"]:
        for plan in row["reporting_plans"]:
            pid = base_id(plan)
            if not pid or not pid.startswith(issuer + state):
                continue
            require(
                plan["issuer_name"] == "Wellpoint"
                and plan["plan_name"].startswith(
                    "Wellpoint " + state + " Essential-INDIV-"
                )
                and {item["location"] for item in row["in_network_files"]} - other
                == {medical},
                "Review medical file " + pid,
            )
            ids.add(pid)
    with Path("build/pricecheck19/sources.csv").open() as stream:
        require(
            ids
            and {
                r["sha256"]
                for r in csv.DictReader(stream)
                if r["source_without_query"] == medical
            }
            == {digest},
            "Medical source",
        )
    return {
        "state": state,
        "digest": digest,
        "index": url,
        "index_sha": idx,
        "source": medical,
        "plans": sorted(ids),
        "network": state + " HIX Individual Network",
    }


def codes():
    return sorted(
        set(CODES)
        | {r[0] for r in basket() if len(r[0]) == 5 and not r[0].startswith("D")}
    )


def read(job):
    folder, route = job
    digest = route["digest"]
    source = ROOT / "archive/blobs" / digest[:2] / (digest + ".gz")
    dest = folder / digest
    if dest.exists():
        audit = json.loads((dest / "audit.json").read_bytes())
        require(audit["route"] == route and audit["codes"] == codes(), "Input drift")
        for filename, sha in audit["hashes"].items():
            require(hashfile(dest / filename) == sha, "Cache drift")
        return
    require(hashfile(source) == digest, "Changed original")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        part = Path(tmp) / "source"
        result = subprocess.run(
            [
                READER,
                "--input",
                source,
                "--out-dir",
                part,
                "--expected-network",
                route["network"],
                *(["--filter-network"] if route.get("filter_network") else []),
                "--outpatient-only",
                "--codes",
                ",".join(codes()),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        require(result.returncode == 0, result.stderr[-500:])
        meta = json.loads((part / "meta.json").read_bytes())
        require(
            meta["reporting_entity_name"] == route.get("entity", "Wellpoint")
            and meta["last_updated_on"] == DAY
            and meta["rate_rows"]
            and meta["provider_rows"],
            "Unexpected disclosure",
        )
        with duckdb.connect(config={"threads": 2}) as db:
            p = str(part / "providers.parquet")
            groups = db.execute(
                "select tin_type,count(*),count(distinct tin),count(distinct npi) from read_parquet(?) group by all",
                [p],
            ).fetchall()
            missing = db.execute(
                """select distinct l.provider_group_id from read_parquet(?) l anti join read_parquet(?) r using(provider_group_id)""",
                [str(part / "rate_providers.parquet"), p],
            ).fetchall()
            require(
                missing == ([(6660000000303,)] if route["state"] == "TX" else []),
                "Review missing provider group",
            )
        audit = {
            "unresolved": missing,
            "route": route,
            "codes": codes(),
            "groups": groups,
            "hashes": {p.name: hashfile(p) for p in part.iterdir()},
        }
        (part / "audit.json").write_text(json.dumps(audit, indent=2))
        part.rename(dest)
        print(route["state"], groups, meta["rate_rows"], flush=True)


QUEUE_VERSION = 2
OUTPUTS = ("providers.parquet", "rate_providers.parquet", "rates.parquet", "meta.json")
MAX_WORKERS = 4
MAX_FILE = 2_000_000_000


def _scope(route):
    # Scores change on each refresh, independently of extraction inputs.
    return {
        k: v
        for k, v in route.items()
        if k not in {"offerings", "priority", "roster_rows"}
    }


def _check_route(route):
    state, plans, network = route["state"], route["plans"], route["network"]
    require(re.fullmatch("[0-9a-f]{64}", route["digest"]), "Invalid digest")
    require(
        re.fullmatch("[A-Z]{2}", state)
        and plans
        and plans == sorted(set(plans))
        and all(re.fullmatch(r"[0-9]{5}" + state + r"[0-9]{7}", p) for p in plans),
        "Invalid plan scope",
    )
    require(
        network.strip()
        and route["networks"] == [network]
        and route["network_id"]
        and route["filter_network"] is False
        and route["action"] == "review typed roster",
        "Mixed or missing network",
    )


def validate_batch_audit(sub, audit):
    """Only accept a complete cache from this reader and strict extraction policy."""
    route = audit["route"]
    _check_route(route)
    require(
        sub.resolve() == sub.absolute()
        and sub.name == route["digest"]
        and audit["queue_version"] == QUEUE_VERSION
        and audit["codes"] == codes()
        and audit["reader_sha"] == sub.parent.name == hashfile(READER),
        "Reader, code or source drift",
    )
    require(set(audit["hashes"]) == set(OUTPUTS), "Incomplete batch manifest")
    for name in OUTPUTS:
        path = sub / name
        require(
            path.is_file()
            and not path.is_symlink()
            and hashfile(path) == audit["hashes"][name],
            "Batch checksum mismatch",
        )


def _stamp(path):
    try:
        st = path.stat()
    except OSError:
        return None
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def _receipt_key(folder, route, selected_codes):
    # Cheap scheduling hints only. Reconciliation independently checks all hashes.
    dest = folder / route["digest"]
    return {
        "version": QUEUE_VERSION,
        "reader": folder.name,
        "codes": selected_codes,
        "scope": _scope(route),
        "input": _stamp(Path(route["source_path"])),
        "outputs": [_stamp(dest / name) for name in (*OUTPUTS, "audit.json")],
    }


def _completed(folder, route, selected_codes, retry_failed):
    receipt = folder / (route["digest"] + ".json")
    if not receipt.is_file():
        return False
    try:
        prior = json.loads(receipt.read_bytes())
        statuses = {"cached", "extracted", "empty"}
        if not retry_failed:
            statuses.add("failed")
        return prior["result"]["status"] in statuses and prior["key"] == _receipt_key(
            folder, route, selected_codes
        )
    except ValueError, OSError, TypeError, KeyError:
        return False


def queue_routes(
    db,
    limit=25,
    min_roster_rows=25,
    states=None,
    allow_multiple_networks=False,
    *,
    folder=None,
    retry_failed=False,
):
    """Build generalized typed-roster extraction routes from billing_review."""
    if limit <= 0:
        return []
    require(not allow_multiple_networks, "Mixed networks require separate scope review")
    selected_codes = codes() if folder else []
    rows = db.execute(
        """select r.sha, r.action, r.networks, r.markets, r.offerings,
                   r.roster_rows, r.priority, a.path
            from billing_review r
            join asset a using(sha)
            where r.action='review typed roster'
              and r.priority > 0
              and coalesce(r.roster_rows, 0) >= ?
              and r.markets is not null
              and instr(r.markets, ',') = 0
            order by r.priority desc, r.sha""",
        (min_roster_rows,),
    ).fetchall()
    allowed_states = {s.upper() for s in states} if states else None
    # Project once instead of scanning the same state for each source digest.
    # Preserve every label so a matching subset cannot conceal an ambiguous route.
    scopes = {}
    for state, plan, network, label in db.execute(
        "select distinct state,plan,network,name from offering where basis='exact'"
    ):
        scopes.setdefault((state, plan), set()).add((network, label))
    routes = []
    for (
        sha,
        action,
        networks_raw,
        market,
        offerings,
        roster_rows,
        priority,
        asset_path,
    ) in rows:
        if not isinstance(market, str):
            continue
        state = market.strip().upper()
        if allowed_states and state not in allowed_states:
            continue
        try:
            networks = json.loads(networks_raw or "[]")
        except ValueError, TypeError:
            continue
        if (
            not isinstance(networks, list)
            or len(networks) != 1
            or not isinstance(networks[0], str)
        ):
            continue
        plans = [
            p
            for (p,) in db.execute(
                "select distinct plan from evidence where sha=? and basis='exact' order by plan",
                (sha,),
            )
            if (state, p) in scopes
        ]
        pairs = {pair for p in plans for pair in scopes[state, p]}
        if len(pairs) != 1:
            continue
        ((network_id, label),) = pairs
        if label != networks[0]:
            continue
        url_row = db.execute(
            "select url from source where sha=? order by url limit 1", (sha,)
        ).fetchone()
        if not url_row or not url_row[0] or not asset_path:
            continue
        route = {
            "state": state,
            "digest": sha,
            "source_path": asset_path,
            "source": url_row[0],
            "plans": plans,
            "network_id": network_id,
            "network": networks[0],
            "networks": networks,
            "filter_network": False,
            "action": action,
            "offerings": int(offerings or 0),
            "roster_rows": int(roster_rows or 0),
            "priority": round(float(priority or 0.0), 4),
        }
        try:
            _check_route(route)
        except ValueError, TypeError:
            continue
        if folder and _completed(folder, route, selected_codes, retry_failed):
            continue
        routes.append(route)
        if len(routes) >= limit:
            break
    return routes


def extract_candidate(job):
    """Run the typed-roster billing reader on a generalized queue route."""
    folder, route = job
    _check_route(route)
    digest = route["digest"]
    source = Path(route["source_path"])
    dest = folder / digest
    before = _stamp(source)
    require(source.is_file(), f"Missing asset {source}")
    require(hashfile(source) == digest, "Source checksum mismatch")
    require(hashfile(READER) == folder.name, "Billing reader drift")
    if dest.exists():
        audit = json.loads((dest / "audit.json").read_bytes())
        validate_batch_audit(dest, audit)
        require(_scope(audit["route"]) == _scope(route), "Queue route changed")
        return {"digest": digest, "state": route["state"], "status": "cached"}
    cmd = [
        "prlimit",
        f"--fsize={MAX_FILE}",
        "--as=4000000000",
        "--core=0",
        "--",
        str(READER),
        "--input",
        str(source),
        "--outpatient-only",
        "--codes",
        ",".join(codes()),
    ]
    # The Rust reader rejects any mixed or missing label in strict mode.
    cmd.extend(["--expected-network", route["network"]])
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        part = Path(tmp) / "source"
        result = subprocess.run(
            [*cmd, "--out-dir", str(part)],
            capture_output=True,
            text=True,
            check=False,
            timeout=900,
        )
        if result.returncode != 0:
            return {
                "digest": digest,
                "state": route["state"],
                "status": "failed",
                "error": result.stderr[-400:],
            }
        require(before == _stamp(source), "Source changed during extraction")
        meta = json.loads((part / "meta.json").read_bytes())
        if (
            not meta.get("rate_rows")
            or not meta.get("provider_rows")
            or not meta.get("rate_provider_rows")
        ):
            return {
                "digest": digest,
                "state": route["state"],
                "status": "empty",
                "rate_rows": meta.get("rate_rows", 0),
                "provider_rows": meta.get("provider_rows", 0),
            }
        with duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "1GB",
                "temp_directory": tmp,
                "max_temp_directory_size": "1GB",
            }
        ) as db:
            p = str(part / "providers.parquet")
            groups = db.execute(
                "select tin_type,count(*),count(distinct tin),count(distinct npi) from read_parquet(?) group by all",
                [p],
            ).fetchall()
            missing = db.execute(
                """select distinct l.provider_group_id from read_parquet(?) l anti join read_parquet(?) r using(provider_group_id)""",
                [str(part / "rate_providers.parquet"), p],
            ).fetchall()
        audit = {
            "queue_version": QUEUE_VERSION,
            "reader_sha": folder.name,
            "unresolved": [r[0] for r in missing],
            "route": route,
            "codes": codes(),
            "meta": {
                k: meta.get(k)
                for k in (
                    "reporting_entity_name",
                    "last_updated_on",
                    "rate_rows",
                    "provider_rows",
                    "rate_provider_rows",
                )
            },
            "groups": groups,
            "hashes": {name: hashfile(part / name) for name in OUTPUTS},
        }
        (part / "audit.json").write_text(json.dumps(audit, indent=2))
        part.rename(dest)
        return {
            "digest": digest,
            "state": route["state"],
            "status": "extracted",
            "rate_rows": meta["rate_rows"],
            "provider_rows": meta["provider_rows"],
            "unresolved_groups": len(missing),
        }


def _worker(job):
    folder, route = job
    started = time.time()
    try:
        result = extract_candidate(job)
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        AttributeError,
        duckdb.Error,
    ) as exc:
        result = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:400]}
    result.update(
        digest=route["digest"],
        state=route["state"],
        at=started,
        seconds=time.time() - started,
    )
    if result["status"] in {"failed", "empty"}:
        from scripts.marketplace_discovery import category

        error = result.get("error", "")
        result["reason"] = (
            "missing file"
            if "Missing asset" in error
            else "insufficient matching evidence"
            if not error or "network" in error.lower()
            else "timeout"
            if "TimeoutExpired" in error
            else category(None, error) or "unsupported format"
        )
    receipt = folder / (route["digest"] + ".json")
    try:
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as tmp:
            json.dump(
                {"key": _receipt_key(folder, route, codes()), "result": result}, tmp
            )
        Path(tmp.name).replace(receipt)
    except OSError as exc:
        result["receipt_error"] = str(exc)
    return result


def run_queue(
    inventory_db=None,
    limit=25,
    min_roster_rows=25,
    states=None,
    allow_multiple_networks=False,
    max_workers=4,
    dry_run=False,
    retry_failed=False,
):
    from scripts.marketplace_discovery import DEST

    db_path = Path(inventory_db) if inventory_db else (DEST / "inventory.sqlite")

    def select(folder):
        db = sqlite3.connect(db_path.absolute().as_uri() + "?mode=ro", uri=True)
        try:
            db.execute("pragma temp_store=memory")
            db.execute("begin")
            return queue_routes(
                db,
                limit=limit,
                min_roster_rows=min_roster_rows,
                states=states,
                allow_multiple_networks=allow_multiple_networks,
                folder=folder,
                retry_failed=retry_failed,
            )
        finally:
            db.close()

    def output():
        return (
            ROOT
            / "normalized/national-coverage/billing-batch"
            / f"v{QUEUE_VERSION}"
            / hashfile(READER)
        )

    if dry_run:
        routes = select(output() if READER.is_file() else None)
        return {"dry_run": True, "selected": len(routes), "routes": routes}

    require(limit > 0 and max_workers > 0, "Use positive limit and worker counts")
    # Bound the reserved wave to eligible work. Re-select under the storage lock
    # so a concurrent coordinator cannot cause duplicate extraction.
    pending = select(output() if READER.is_file() else None)
    if not pending:
        return {"folder": None, "selected": 0, "results": []}
    limit = len(pending)
    workers = min(MAX_WORKERS, max_workers, limit)
    # Even a failed reader may write four maximum-sized files before cleanup.
    with reservation(len(OUTPUTS) * MAX_FILE * limit + workers * 1_100_000_000):
        folder = data_directory(output())
        routes = select(folder)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_worker, [(folder, route) for route in routes]))
    return {"folder": str(folder), "selected": len(routes), "results": results}


def run():
    with reservation(12_000_000_000):
        folder = data_directory(
            ROOT / "normalized/national-coverage/billing" / hashfile(READER)
        )
        print(folder, flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(read, [(folder, medical_route(state)) for state in MARKETS]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-queue", action="store_true")
    parser.add_argument("--inventory-db", type=Path)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--min-roster-rows", type=int, default=25)
    parser.add_argument("--state", action="append", dest="states")
    parser.add_argument("--allow-multiple-networks", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    if args.from_queue:
        summary = run_queue(
            inventory_db=args.inventory_db,
            limit=args.limit,
            min_roster_rows=args.min_roster_rows,
            states=args.states,
            allow_multiple_networks=args.allow_multiple_networks,
            max_workers=args.workers,
            dry_run=args.dry_run,
            retry_failed=args.retry_failed,
        )
        print(json.dumps(summary, indent=2), flush=True)
    else:
        run()


if __name__ == "__main__":
    main()

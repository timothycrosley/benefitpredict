"""Recover medical rosters with an explicit organization NPI as billing identifier."""

import argparse
import csv
import json
import sqlite3
import subprocess
import tempfile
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


def queue_routes(
    db,
    limit=25,
    min_roster_rows=25,
    states=None,
    allow_multiple_networks=False,
):
    """Build generalized typed-roster extraction routes from billing_review."""
    actions = ["review typed roster"]
    if allow_multiple_networks:
        actions.append("multiple networks")
    placeholders = ",".join("?" for _ in actions)
    rows = db.execute(
        f"""select r.sha, r.action, r.networks, r.markets, r.plans, r.offerings,
                   r.roster_rows, r.priority, a.path
            from billing_review r
            join asset a using(sha)
            where r.action in ({placeholders})
              and r.priority > 0
              and coalesce(r.roster_rows, 0) >= ?
              and r.markets is not null
              and instr(r.markets, ',') = 0
            order by r.priority desc, r.sha""",
        (*actions, min_roster_rows),
    ).fetchall()
    allowed_states = {s.upper() for s in states} if states else None
    routes = []
    for sha, action, networks_raw, market, _plans, offerings, roster_rows, priority, asset_path in rows:
        state = market.strip().upper()
        if allowed_states and state not in allowed_states:
            continue
        networks = json.loads(networks_raw or "[]")
        if action == "review typed roster" and len(networks) > 1:
            continue
        plan_ids = [
            p
            for (p,) in db.execute(
                """select distinct e.plan from evidence e
                   join offering o on o.plan=e.plan
                   where e.sha=? and o.state=?
                   order by 1""",
                (sha, state),
            ).fetchall()
        ]
        if not plan_ids:
            continue
        url_row = db.execute(
            "select url from source where sha=? order by url limit 1", (sha,)
        ).fetchone()
        routes.append(
            {
                "state": state,
                "digest": sha,
                "source_path": asset_path,
                "source": url_row[0] if url_row else "",
                "plans": plan_ids,
                "network": networks[0] if len(networks) == 1 else "",
                "networks": networks,
                "filter_network": len(networks) == 1,
                "action": action,
                "offerings": int(offerings or 0),
                "roster_rows": int(roster_rows or 0),
                "priority": round(float(priority or 0.0), 4),
            }
        )
        if len(routes) >= limit:
            break
    return routes


def extract_candidate(job):
    """Run the typed-roster billing reader on a generalized queue route."""
    folder, route = job
    digest = route["digest"]
    source = Path(route["source_path"])
    dest = folder / digest
    if dest.exists() and (dest / "audit.json").is_file():
        audit = json.loads((dest / "audit.json").read_bytes())
        if audit.get("codes") == codes():
            for filename, sha in audit.get("hashes", {}).items():
                require(hashfile(dest / filename) == sha, "Cache drift")
            return {"digest": digest, "state": route["state"], "status": "cached"}
    require(source.is_file(), f"Missing asset {source}")
    cmd = [
        str(READER),
        "--input",
        str(source),
        "--outpatient-only",
        "--codes",
        ",".join(codes()),
    ]
    if route.get("network"):
        cmd.extend(["--expected-network", route["network"]])
        if route.get("filter_network"):
            cmd.append("--filter-network")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        part = Path(tmp) / "source"
        result = subprocess.run(
            [*cmd, "--out-dir", str(part)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return {
                "digest": digest,
                "state": route["state"],
                "status": "failed",
                "error": result.stderr[-400:],
            }
        meta = json.loads((part / "meta.json").read_bytes())
        if not meta.get("rate_rows") or not meta.get("provider_rows"):
            return {
                "digest": digest,
                "state": route["state"],
                "status": "empty",
                "rate_rows": meta.get("rate_rows", 0),
                "provider_rows": meta.get("provider_rows", 0),
            }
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
        audit = {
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
            "hashes": {f.name: hashfile(f) for f in part.iterdir()},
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


def run_queue(
    inventory_db=None,
    limit=25,
    min_roster_rows=25,
    states=None,
    allow_multiple_networks=False,
    max_workers=4,
    dry_run=False,
):
    from scripts.marketplace_discovery import DEST

    db_path = Path(inventory_db) if inventory_db else (DEST / "inventory.sqlite")
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    try:
        routes = queue_routes(
            db,
            limit=limit,
            min_roster_rows=min_roster_rows,
            states=states,
            allow_multiple_networks=allow_multiple_networks,
        )
    finally:
        db.close()
    if dry_run:
        return {"dry_run": True, "selected": len(routes), "routes": routes}
    with reservation(12_000_000_000):
        folder = data_directory(
            ROOT / "normalized/national-coverage/billing-batch" / hashfile(READER)
        )
        with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
            results = list(
                pool.map(extract_candidate, [(folder, route) for route in routes])
            )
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
        )
        print(json.dumps(summary, indent=2), flush=True)
    else:
        run()


if __name__ == "__main__":
    main()

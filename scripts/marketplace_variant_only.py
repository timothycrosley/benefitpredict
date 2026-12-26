"""Screen variant-only historical routes without transferring rates from peers."""

import gzip
import hashlib
import json
from compression import zstd

from scripts.marketplace_oscar_ga_hold import isolated, signature
from scripts.national_verify import require
from scripts.wa_storage import ROOT

ROSTER = "c149684234a2b7c1f93687a66d7325af11b8536d7f480e47362370cc889c5859"
# Index identity, exact URL and rate SHA pairs, suffixes, file count, same-route
# individual standard peers. Florida 050 belongs to the separate mixed review.
SCOPE = {
    "FL": (
        "e047974336c49717942e75d4dc2a14873e5daa5b5808e57688adfac48e8ba5c7",
        "https://apps.hf.org/applications/dn/cms_json/files/tic/index.json",
        "5518374913d235ee4387c7962b44232f10b74f11125ababdcc869c7d71813384",
        ("00",),
        1,
        0,
    ),
    "MT": (
        "20c2469fe43cfbe3d985394e4c6264d23a4afc1b7b70a89dec920fd33835bc10",
        "https://mrf.mmsanalytics.com/talon-mrf-generation/tocs/spyglass/mountain-health-co-op/2026-12-02_mountain-health-co-op_master_index.json",
        "ec4b62d97c3f540c1c033c982284019d02ce6fcde791e152ecdf052d09a794bf",
        ("06",),
        28,
        4,
    ),
    "OH": (
        "4e1d537e6d5f84d3a8e12fa5fe98275f80e21016e64ac5e96abc1e09c160f94a",
        "https://files.myplancentral.com/TIC/TOC/2026-12-01_SummaCare_index.json.gz",
        "556b520926b06c43576b3855825d9b1cc57a80368920bb6ff0c7f9774e09d74b",
        ("04", "05", "06"),
        40,
        11,
    ),
}
TARGETS = {
    "FL": ["36194FL016" + f"{j:04d}" for j in (9, 11, 12, 13)]
    + [f"36194FL{p:03d}{j:04d}" for p in (41, 44, 45, 46, 47, 48) for j in (1, 2, 3)],
    "MT": ["32225MT0150008"],
    "OH": ["52664OH1530030", "52664OH1540004"],
}


def validate(structures, pid, suffixes, locations):
    seen = []
    peers = set()
    for i, s in enumerate(structures):
        urls = [f["location"] for f in s.get("in_network_files", [])]
        same = set(urls) == locations and len(urls) == len(locations)
        for plan in s["reporting_plans"]:
            raw = plan["plan_id"]
            key = raw.replace("-", "")
            individual = (
                plan["plan_id_type"].lower() == "hios"
                and plan["plan_market_type"].lower() == "individual"
            )
            if key[:14] == pid:
                require(
                    individual and same and raw == key,
                    "Additional or ambiguous variant route",
                )
                seen.append((key[14:], i))
            elif (
                same
                and individual
                and key.startswith(pid[:7])
                and len(key) == 16
                and key[14:] == "01"
            ):
                peers.add(key[:14])
    require(tuple(sorted(v for v, _ in seen)) == suffixes, "Individual variants drift")
    return sorted(seen), sorted(peers)


def index_doc(state, digest):
    compressed = state == "OH"
    path = (
        ROOT
        / "archive/blobs"
        / digest[:2]
        / (digest + (".gz" if compressed else ".json.zst"))
    )
    if compressed:
        require(
            path.stat().st_size < 100000
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "SummaCare index drift",
        )
    with (gzip if compressed else zstd).open(path) as f:
        raw = f.read(7_000_000)
    require(
        len(raw) < 7_000_000
        and (compressed or hashlib.sha256(raw).hexdigest() == digest),
        "Variant index drift",
    )
    return json.loads(raw)


def sources(db, pid, expected, pin):
    routes = [
        tuple(r)
        for r in db.execute(
            "select url,basis from routes where plan=? order by url", (pid,)
        )
    ]
    require(
        len(routes) == expected and all(b == "exact" for _, b in routes),
        "Alternate route",
    )
    pairs = [
        (u, r[0])
        for u, _ in routes
        for r in db.execute("select sha from source where url=? order by sha", (u,))
    ]
    require(len(pairs) == expected and signature(pairs) == pin, "Source list drift")
    evidence = [
        tuple(r)
        for r in db.execute(
            "select sha,basis from evidence where plan=? order by sha,basis", (pid,)
        )
    ]
    require(
        evidence == sorted((sha, "exact") for _, sha in pairs), "Independent evidence"
    )
    return {u for u, _ in pairs}


def audit(db):
    records = []
    rows = []
    for state, (digest, index, pin, suffixes, count, expected) in SCOPE.items():
        doc = index_doc(state, digest)
        for pid in TARGETS[state]:
            locations = sources(db, pid, count, pin)
            seen, peers = validate(doc["reporting_structure"], pid, suffixes, locations)
            require(len(peers) == expected, "Changed same-route peers")
            prior = [
                tuple(r)
                for r in db.execute(
                    """select plan,county,issuer,network,basis,services,negotiated,scoped,denominator from offering where state=? and plan=? order by county""",
                    (state, pid),
                )
            ]
            rows.extend(prior)
            require(prior and len({r[3] for r in prior}) == 1, "Unexpected networks")
            network = prior[0][3]
            for peer in peers:
                require(
                    {
                        r[0]
                        for r in db.execute(
                            "select network from offering where state=? and plan=?",
                            (state, peer),
                        )
                    }
                    == {network},
                    "Peer network drift",
                )
            scope = (
                "Off-exchange -00 only"
                if state == "FL"
                else "Cost-sharing variants only"
            )
            records.append(
                (
                    pid,
                    network,
                    digest,
                    index,
                    doc["last_updated_on"],
                    json.dumps(seen),
                    pin,
                    count,
                    json.dumps(peers),
                    scope
                    + ". No standard -01 route for this plan. Preserve historical network leads only.",
                )
            )
    totals = len(rows), sum(r[5] > 0 for r in rows), sum(r[5] for r in rows)
    require(
        len(records) == 25
        and totals == (92, 91, 15900)
        and signature(sorted(rows)) == ROSTER,
        "Variant-only baseline drift",
    )
    return records, totals


def apply(db):
    isolated(db)
    records, totals = audit(db)
    plans = tuple(r[0] for r in records)
    keys = ",".join("?" for _ in plans)
    for table in (
        "verified_unit",
        "product_unit",
        "product_component",
        "hospital_unit",
        "clinician_unit",
        "official_supply",
    ):
        require(
            not db.execute(
                f"select 1 from {table} where plan in ({keys}) limit 1", plans
            ).fetchone(),
            "Independent evidence in " + table,
        )
    params = [(r[0][5:7], r[0], r[1]) for r in records]
    db.execute("savepoint variant_only")
    try:
        db.execute(
            """create table if not exists variant_only_hold(plan text primary key,network text,index_sha text,index_url text,index_date text,variant_structures text,source_list_sha text,source_count integer,standard_peers text,reason text)"""
        )
        db.executemany(
            "insert or replace into variant_only_hold values(?,?,?,?,?,?,?,?,?,?)",
            records,
        )
        inserted = db.executemany(
            """insert into rate_overlap_hold(state,plan_id,county,network,services,negotiated,scoped)
   select state,plan,county,network,services,negotiated,scoped from offering where state=? and plan=? and network=?""",
            params,
        )
        require(inserted.rowcount == totals[0], "Unexpected variant hold count")
        changed = db.executemany(
            "update offering set services=0,negotiated=0,scoped=0 where state=? and plan=? and network=?",
            params,
        )
        require(changed.rowcount == totals[0], "Unexpected affected rows")
    except BaseException:
        db.execute("rollback to variant_only")
        raise
    finally:
        db.execute("release variant_only")
    return totals

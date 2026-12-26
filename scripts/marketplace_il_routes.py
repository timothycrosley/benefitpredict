"""Private Illinois inferred continuity only. No current rates or participation."""

import hashlib
import json
import sqlite3
from compression import zstd
from pathlib import Path

import duckdb

from scripts.marketplace_blue_routes import BASIS
from scripts.marketplace_discovery import ARCHIVE
from scripts.marketplace_extensions import validate_files
from scripts.marketplace_il_areas import LABEL, PIN
from scripts.marketplace_illinois_areas import HISTORY, PINS_IL, historical
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PIN_ROUTES = "b8461c1b59c3a2f901783bb7a62e545a637a456695470cf13b5730fe340989d5"
EXCLUSION = (
    ROOT / "reports/national-discovery/il-clinician-review-77h4u01b/evidence.json"
)
NETWORKS = {
    "36096IL099": ("ILN009", "Blue Choice Preferred PPO", "231af5072289b71d3400"),
    "36096IL138": ("ILN003", "MyBlue Plus POS", "c54c6593fb3ec72aa51a"),
}
FILES = {
    "plans.parquet": "6c19cbf06a9e8d3b827cde29f76f49bd27aa8a243ffeb1976f282de037bb6411",
    "prices.parquet": "ad7fff2583b24baea89d5bc91c4e536be35c82b464f21d512fc52a06ea2a4158",
    "providers.parquet": "0930d530dbfcfbdc0fdbf2694403f7c3e9d3e6bf5609118d184961d1fea3ff1e",
}


def archive_sources(review):
    idx = review["indexes"]["36096"]
    sha = idx["sha256"]
    require(not ARCHIVE.with_name("catalog.sqlite-wal").exists(), "Archive in use")
    db = sqlite3.connect(ARCHIVE.as_uri() + "?immutable=1&mode=ro", uri=True)
    try:
        require(
            db.execute(
                "select sha256 from indexes where url=?", (idx["index"],)
            ).fetchall()
            == [(sha,)],
            "IL index",
        )
        data = zstd.decompress(
            (ARCHIVE.parent / "blobs" / sha[:2] / (sha + ".json.zst")).read_bytes()
        )
        require(hashlib.sha256(data).hexdigest() == sha, "IL index digest")
        index = json.loads(data)
        require(index["last_updated_on"] == idx["index_stamp"], "IL index date")
        sources = {}
        for product, (net, label, key) in NETWORKS.items():
            f = review["files"][product + "/" + net]
            require(
                f["network_key"] == key
                and f["network_name"] == label.removesuffix(" POS")
                and f["snapshot"] == "2026-11-17",
                "IL product label",
            )
            urls = {
                a["location"]
                for s in index["reporting_structure"]
                if any(
                    p["plan_id"] == product
                    and p["plan_id_type"] == "HIOS"
                    and p["plan_market_type"] == "individual"
                    and p["issuer_name"] == idx["issuer"]
                    for p in s["reporting_plans"]
                )
                for a in s["in_network_files"]
                if a["description"] == f["network_name"] + " in-network file"
            }
            require(urls == {f["source"]}, "IL product file")
            rows = db.execute(
                """select distinct f.sha256 from fetches f join blobs b using(sha256) join files a on a.url=f.url
              where f.url=? and f.bytes=b.served_bytes and f.bytes=a.bytes and f.error is null and f.kind='rate'
              and (f.http in (200,206) or (f.http is null and f.source like 'local /%'))""",
                (f["source"],),
            ).fetchall()
            require(rows == [(f["sha256"],)], "IL rate digest")
            sources[key] = f
        return sources
    finally:
        db.close()


def observations(d, sources):
    q = d.execute
    q("create temp table approved(network varchar,sha varchar)")
    d.executemany(
        "insert into approved values (?,?)",
        [(k, f["sha256"]) for k, f in sources.items()],
    )
    n, valid = (
        q("""select count(*),countif(basis='negotiated' and scope='single network' and snapshot=date '2026-11-17'
      and sources=[sha] and len(cents)=1 and cents[1]>0) from prices join approved using(network)""").fetchone()
    )
    require(n == valid and n > 0, "IL single network price scope")
    require(
        q(
            "select * from providers where county='17031' and provider_id=1499"
        ).fetchall()
        == [("17031", 1499, "Vhs West Suburban Medical Center", "OAK PARK")],
        "Cook County exclusion",
    )
    q("""create temp table observed as select network,county,code,max(n) n,max(kept) kept from (
       select network,county,code,role,modifier,count(distinct provider_id) n,
         count(distinct provider_id) filter(where not (network='231af5072289b71d3400' and county='17031' and provider_id=1499)) kept
       from prices join approved using(network) semi join basket using(code) group by all)
       group by all""")
    require(
        q("""select count(*),countif(n=negotiated and n>0 and scoped and not supplement and not undated),
          countif(kept<n) from observed full join (select * from services semi join approved using(network) where state='IL') using(network,county,code)""").fetchone()
        == (12870, 12870, 37),
        "IL service score mismatch",
    )
    return {
        (c, k): (n, t)
        for c, k, n, t in q(
            "select county,network,count(*),countif(kept>=3) from observed where kept>0 group by all"
        ).fetchall()
    }


def eligible(r, history, prior, counts):
    pid, c = r["hios_id"], r["county"]
    net, _, k = NETWORKS[pid[:10]]
    if r["tier"] != "inferred_continuing":
        return False
    require(
        r["file_key"] == pid[:10] + "/" + net
        and not r["zips"]
        and r["network"] == net
        and r["prior_status"] == "priced"
        and r["relation"] == "same plan network area and ZIPs"
        and pid in history
        and history[pid][:2] == (net, r["service_area"])
        and c in history[pid][2]
        and (pid, c, k) in prior
        and counts.get((c, k)) == (r["basket"], r["comparable"])
        and r["basket"] > 0,
        "IL continuity conflict",
    )
    return True


def audit(db, folder):
    require(
        hashfile(folder / "routes.json") == PIN_ROUTES
        and hashfile(HISTORY) == PINS_IL[HISTORY]
        and hashfile(EXCLUSION)
        == "50bf8b5742f447935a7a91f9db60395f5b4d0863f7ab9eb24ce355a4fa9b2fab",
        "IL evidence changed",
    )
    review = json.loads((folder / "routes.json").read_bytes())
    held = json.loads(EXCLUSION.read_bytes())
    require(
        all(held[k] == v for k, v in review["excluded_provider"].items()),
        "IL exclusion changed",
    )
    sources = archive_sources(review)
    validate_files(STAGE / "IL", FILES)
    score = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    validate_files(
        score,
        {
            "basket.parquet": review["inputs"][str(score / "basket.parquet")],
            "services.parquet": "352d82c18fb9b3687b5bbe497d10040fde27c281748c48fba90b55408730e717",
        },
    )
    history = historical()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "420MB", "max_temp_directory_size": "0GB"}
    ) as d:
        for table in ("plans", "prices", "providers", "basket", "services"):
            d.read_parquet(
                str(
                    (score if table in ("basket", "services") else STAGE / "IL")
                    / (table + ".parquet")
                )
            ).create_view(table)
        prior = {
            (p, c, k)
            for p, c, k, label in d.execute("""select plan_id,county,network,trim(network_name) from plans
          where year=2026 and evidence='network-name match' and carrier='Blue Cross Blue Shield of Illinois'""").fetchall()
            if p[:10] in NETWORKS and NETWORKS[p[:10]][1].removesuffix(" POS") == label
        }
        counts = observations(d, sources)
    current = {
        (p, c): (net, area, label)
        for p, c, net, area, label in db.execute(
            """select o.plan,o.county,p.network,p.service_area,o.name from offering o
        join preliminary_plan p using(state,plan) join preliminary_area a using(state,plan,county)
        join official_supply s using(state,plan,county) join listing_proof l using(plan,county)
        where o.state='IL' and o.issuer='36096' and o.prior=? and not a.partial and coalesce(a.zips,'')=''
          and s.sha=? and s.submission='URR-36096IL-2027-10' and json_extract(l.detail,'$.review_sha')=s.sha
          and json_extract(l.detail,'$.network')=p.network and json_extract(l.detail,'$.service_area')=p.service_area
          and json_extract(l.detail,'$.hios_id')=o.plan and json_extract(l.detail,'$.county')=o.county
          and json_extract(l.detail,'$.network_label')=o.name""",
            (LABEL, PIN),
        )
    }
    matches = []
    for r in review["rows"]:
        p, c = r["hios_id"], r["county"]
        if p[:10] not in NETWORKS:
            continue
        net, label, k = NETWORKS[p[:10]]
        require(
            current.get((p, c)) == (net, r["service_area"], label),
            "IL admitted geography",
        )
        if eligible(r, history, prior, counts):
            matches.append((p, c, k, *counts[c, k], sources[k]["sha256"]))
    require(
        len(current) == 846
        and len(matches) == 729
        and len({m[0] for m in matches}) == 119,
        "IL route count",
    )
    return matches, review["indexes"]["36096"], sources


def merge(db, folder, matches, idx, sources):
    with db:
        db.execute(
            "create table if not exists supply_route(plan,county,network,basis,sha,primary key(plan,county,sha)) without rowid"
        )
        db.execute(
            "insert or ignore into source values(?,?)", (idx["index"], idx["sha256"])
        )
        db.executemany(
            "insert or ignore into source values(?,?)",
            [(f["source"], f["sha256"]) for f in sources.values()],
        )
        for pid, c, k, total, choices, sha in matches:
            existing = db.execute(
                "select network,basis,services,negotiated,scoped,weight from offering where state='IL' and plan=? and county=?",
                (pid, c),
            ).fetchone()
            links = db.execute(
                "select network,basis,sha from supply_route where plan=? and county=?",
                (pid, c),
            ).fetchall()
            catalog = db.execute(
                "select network,basis from catalog where state='IL' and year=2027 and plan=?",
                (pid,),
            ).fetchall()
            require(
                catalog in ([(None, None)], [(k, BASIS)]), "IL route catalog conflict"
            )
            if existing == (k, BASIS, total, total, 0, 0):
                require(
                    links == [(k, BASIS, sha)]
                    and catalog == [(k, BASIS)]
                    and db.execute(
                        "select choices from official_supply where state='IL' and plan=? and county=?",
                        (pid, c),
                    ).fetchone()
                    == (choices,),
                    "IL resume evidence",
                )
            else:
                require(
                    existing == (None, None, 0, 0, 0, 0) and not links,
                    "IL prior route conflict",
                )
                db.execute(
                    "update offering set network=?,basis=?,services=?,negotiated=? where state='IL' and plan=? and county=?",
                    (k, BASIS, total, total, pid, c),
                )
                db.execute(
                    "update official_supply set choices=? where state='IL' and plan=? and county=?",
                    (choices, pid, c),
                )
                db.execute(
                    "update catalog set network=?,basis=? where state='IL' and year=2027 and plan=?",
                    (k, BASIS, pid),
                )
                db.execute(
                    "insert into supply_route values(?,?,?,?,?)",
                    (pid, c, k, BASIS, sha),
                )
            db.execute(
                "insert or ignore into contribution values('supplemental_inferred',?,'discovery',?)",
                (pid + "/" + c, idx["sha256"]),
            )
        db.execute("replace into imported values('il_routes',?)", (str(folder),))


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='il_routes'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    folder = Path(folder)
    merge(db, folder, *audit(db, folder))

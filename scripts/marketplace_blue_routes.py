"""Blue Plus historical local price continuity. Never direct participation or premiums."""

import csv
import hashlib
import json
import sqlite3
from collections import defaultdict
from compression import zstd
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import duckdb

from scripts.marketplace_blue_designs import BLUE, NETWORKS, PINS, PRIOR
from scripts.marketplace_discovery import ARCHIVE
from scripts.marketplace_extensions import validate_files
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT

PUF = ROOT / "raw/parity20/minnesotasbepuf2026.zip"


def former():
    with ZipFile(PUF) as z:

        def rows(name):
            with TextIOWrapper(
                z.open(f"MN{name}05072026.csv"), encoding="cp1252"
            ) as stream:
                for r in csv.DictReader(stream):
                    if (
                        r["ISSUER ID"] == "57129"
                        and r["MARKET COVERAGE"] == "Individual"
                        and r["BUSINESS YEAR"] == "2026"
                        and r["STATE CODE"] == "MN"
                    ):
                        yield r

        names = {r["NETWORK ID"]: r["NETWORK NAME"] for r in rows("Networks")}
        locations = defaultdict(set)
        for r in rows("ServiceAreas"):
            if r["PARTIAL COUNTY"] == "false" and not r["ZIP CODE"]:
                locations[r["SERVICE AREA ID"]].add(r["COUNTY"][-5:])
        return {
            (r["STANDARD COMPONENT ID"], c): (
                r["NETWORK ID"],
                r["SERVICE AREA ID"],
                names[r["NETWORK ID"]],
            )
            for r in rows("Plans")
            if r["PLAN ID"] == r["STANDARD COMPONENT ID"] + "-01"
            and r["DENTAL ONLY PLAN"] == "No"
            for c in locations[r["SERVICE AREA ID"]]
        }


BASIS = "inferred product match"
SHA = "5d4f1c7bc83c26d3dff9e370be4b09106ea1cc2c4f63700097b783994c121f11"
INDEX = "https://mktg.bluecrossmn.com/mrf/2026/2026-12-01_Blue_Cross_and_Blue_Shield_of_Minnesota_index.json"
FILES = {
    "plans.parquet": "7237bec68b7e6a0572f871e75b1e68f4f2995eaa2930bab2a4fedee0c46e45bf",
    "prices.parquet": "4f0f9a79e331d59daf054d3b8b909db0fe71f771d6a039b110604a434bdc9bb3",
}
PUF_SHA = "0b23dea50073639221cb9f5b9ff74f96dcf11ee52f0c560796ca348afcd1ca02"
LOCAL = {
    "57129MN015": ("MNN007", "da40e8cd4077549bd920", "5022", 23),
    "57129MN009": ("MNN005", "263cacd781d5832756b1", "5031", 24),
    "57129MN054": ("MNN012", "d0412742273779c88c09", "5044", 25),
}


def network_files(index, product):
    key, _, code, n = LOCAL[product]
    label = NETWORKS[key].removesuffix(" Network")
    groups = []
    for group in index["reporting_structure"]:
        if any(
            p["plan_id"] == product
            and p["plan_id_type"] == "hios"
            and p["plan_market_type"] == "individual"
            and p["plan_name"].endswith(":" + label + ":72000000" + code)
            for p in group["reporting_plans"]
        ):
            groups.append(group)
    require(len(groups) == 1, "Missing or ambiguous local product")
    found = [
        f["location"]
        for f in groups[0]["in_network_files"]
        if f["description"] == "Local In-Network Negotiated Rates File"
    ]
    require(
        len(found) == n
        and set(found)
        == {
            f"https://mrfdata.hmhs.com/files/720/mn/inbound/local/2026-11-28_00000{code}_in-network-rates_{i:02d}_of_{n}.json.gz"
            for i in range(1, n + 1)
        },
        "Wrong file scope",
    )
    return found


def archive_sources():
    require(not ARCHIVE.with_name("catalog.sqlite-wal").exists(), "Archive is in use")
    db = sqlite3.connect(ARCHIVE.as_uri() + "?immutable=1&mode=ro", uri=True)
    try:
        require(
            db.execute("select sha256 from indexes where url=?", (INDEX,)).fetchone()
            == (SHA,),
            "Unrecognized index",
        )
        blob = ARCHIVE.parent / "blobs" / "5d" / (SHA + ".json.zst")
        data = zstd.decompress(blob.read_bytes())
        require(hashlib.sha256(data).hexdigest() == SHA, "Blue Plus index drift")
        index = json.loads(data)
        sources = {}
        for product, (_, network, _, size) in LOCAL.items():
            files = {}
            for url in network_files(index, product):
                (row,) = db.execute(
                    """select distinct f.sha256 from fetches f join blobs b using(sha256) join files a on a.url=f.url
      where f.url=? and f.bytes=b.served_bytes and f.bytes=a.bytes and f.http in (200,206)""",
                    (url,),
                ).fetchall()
                files[row[0]] = url
            require(len(files) == size, "Repeated digest")
            sources[network] = files
        return sources
    finally:
        db.close()


def audit(db, score):
    require(
        hashfile(PUF) == PUF_SHA and hashfile(PRIOR / "metadata.json") == PINS[PRIOR],
        "Changed Minnesota evidence",
    )
    validate_files(STAGE / "MN", FILES)
    validate_files(
        PRIOR,
        {
            "plans.parquet": json.loads((PRIOR / "metadata.json").read_bytes())[
                "files"
            ]["plans.parquet"]
        },
    )
    old = former()
    current = {
        (p, c): (network, area, label)
        for p, c, network, area, label in db.execute("""select o.plan,o.county,p.network,p.service_area,o.name from offering o
  join preliminary_area a using(state,plan,county)
  join preliminary_plan p using(state,plan)
  join official_supply s using(state,plan,county)
  join blue_design_corroboration b using(plan)
  where o.state='MN' and o.issuer='57129' and not a.partial and coalesce(a.zips,'')=''
  and s.submission='URR-57129MN-2027-10' and json_extract(b.detail,'$.compared.base[0].network_id')=p.network""")
    }
    require(
        len(current) == 793 and current == old, "Service area, network or year changed"
    )
    sources = archive_sources()
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "400MB", "max_temp_directory_size": "0GB"}
    ) as d:
        q = d.execute
        for name in ("prices", "plans"):
            d.read_parquet(str(STAGE / "MN" / (name + ".parquet"))).create_view(name)
        d.read_parquet(str(PRIOR / "plans.parquet")).create_view("exchange")
        rows = q("""select plan_id,county,network_name,p.network from plans p join exchange e using(plan_id,county,network_name)
  where p.year=2026 and p.evidence='network-name match' and e.year=2027 and e.carrier='Blue Plus'""").fetchall()
        require(
            len(rows) == 793 and {(p, c) for p, c, _, _ in rows} == current.keys(),
            "Plan county continuity",
        )
        for pid, c, label, net in rows:
            key, network, _, _ = LOCAL[pid[:10]]
            require(
                current[pid, c][0] == key
                and current[pid, c][2] == label
                and net == network,
                "Product network",
            )
        d.read_parquet(str(score / "services.parquet")).create_view("svc")
        q(
            """create temp table scoped as from svc where state='MN' and network in (from unnest(?))""",
            [list(sources)],
        )
        q(
            """create temp table linked as from prices semi join scoped using(county,network,code)"""
        )
        require(
            q(
                """select bool_and(coalesce(basis='negotiated' and scope='single network' and snapshot in (date '2026-10-14',date '2026-10-22') and len(sources)>0,false)) from linked"""
            ).fetchone()
            == (True,),
            "Unexpected historical price scope",
        )
        q("""create temp table observed as select county,network,code,max(n) n from (
   select county,network,code,role,modifier,count(distinct provider_id) n from linked group by all
   ) group by all""")
        require(
            q(
                """select count(*),countif(n=negotiated and n>0 and scoped and not supplement and not undated) from observed full join scoped using(county,network,code)"""
            ).fetchone()
            == (7011, 7011),
            "Service totals disagree",
        )
        paths = defaultdict(set)
        for county, network, sha in q(
            "select distinct county,network,unnest(sources) from linked"
        ).fetchall():
            require(sha in sources[network], "Missing product source")
            paths[county, network].add(sha)
        counts = {
            (c, n): (total, choice)
            for c, n, total, choice in q(
                "select county,network,count(*),countif(n>=3) from observed group by 1,2"
            ).fetchall()
        }
        matches = [
            (p, c, net, *counts[c, net], sorted(paths[c, net]))
            for p, c, _, net in rows
            if (c, net) in counts
        ]
        require(
            len(matches) == 600 and len({p for p, *_ in matches}) == 87,
            "Coverage changed",
        )
        return matches, sources


def merge(db, matches, sources):
    with db:
        db.execute(
            "create table if not exists supply_route(plan,county,network,basis,sha,primary key(plan,county,sha)) without rowid"
        )
        db.execute("insert or ignore into source values(?,?)", (INDEX, SHA))
        for files in sources.values():
            db.executemany(
                "insert or ignore into source values(?,?)",
                [(url, h) for h, url in files.items()],
            )
        for pid, c, network, n, choices, digests in matches:
            existing = db.execute(
                "select network,basis,services,negotiated from offering where state='MN' and plan=? and county=?",
                (pid, c),
            ).fetchone()
            if existing != (None, None, 0, 0):
                continue
            require(
                not db.execute(
                    "select 1 from supply_route where plan=? and county=?", (pid, c)
                ).fetchone(),
                "Orphaned prior routes",
            )
            catalog = db.execute(
                "select network,basis from catalog where state='MN' and year=2027 and plan=?",
                (pid,),
            ).fetchall()
            require(catalog in ([(None, None)], [(network, BASIS)]), "Catalog overlap")
            db.execute(
                "update offering set network=?,basis=?,services=?,negotiated=? where state='MN' and plan=? and county=?",
                (network, BASIS, n, n, pid, c),
            )
            db.execute(
                "update official_supply set choices=? where state='MN' and plan=? and county=?",
                (choices, pid, c),
            )
            db.execute(
                "update catalog set network=?,basis=? where state='MN' and year=2027 and plan=?",
                (network, BASIS, pid),
            )
            db.executemany(
                "insert into supply_route values(?,?,?,?,?)",
                [(pid, c, network, BASIS, h) for h in digests],
            )
            db.execute(
                "insert or ignore into contribution values('supplemental_inferred',?,'discovery',?)",
                (pid + "/" + c, SHA),
            )
        db.execute("replace into imported values('blue_routes',?)", (str(BLUE),))


def apply(db, folder):
    if folder is None:
        saved = db.execute(
            "select version from imported where name='blue_routes'"
        ).fetchone()
        if not saved:
            return
        folder = saved[0]
    require(
        Path(folder) == BLUE
        and db.execute(
            "select version from imported where name='blue_designs'"
        ).fetchone()
        == (str(BLUE),),
        "Require current Blue Plus design review",
    )
    score = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    merge(db, *audit(db, score))

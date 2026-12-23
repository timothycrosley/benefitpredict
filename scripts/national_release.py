"""Assemble checked Marketplace plan, provider and price candidates. No uploads."""

import csv
import gzip
import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts.national_batch import KAISER_SC, OUT, read
from scripts.national_catalog import DEST, VERSION, encode
from scripts.national_prices import BASE, CODES
from scripts.national_repair import UNATTRIBUTED
from scripts.national_schedules import supplement
from scripts.wa_lookup import web
from scripts.wa_scan import Scan
from scripts.wa_storage import ROOT, data_directory, reservation

CANDIDATES = ROOT / "staging/national-prices-20261220"
SOURCES = ROOT / "staging/overnight-2026-12-15/plan-sources-2026-12-16l-candidate.csv"
SNAPSHOT = date(2026, 12, 20)
KAISER_NC = "0fa62dd5513d3ac75be4ede3c5ef47d86c6c4b58e434b2765d09b9e71eba7e4d"
# Match scripts/national_kaiser.py. Tulare is split by ZIP and cannot be
# assigned to either region with a county-only key.
SOUTH_CA = ["06025", "06029", "06037", "06059", "06065", "06071", "06073", "06111"]


def hashfile(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def routes(state, historical=None):
    csv.field_size_limit(sys.maxsize)
    with SOURCES.open() as f:
        listings = {r["plan_id"]: r for r in csv.DictReader(f) if r["state"] == state}
    inventory = json.loads(Path("build/pricecheck19/meta.json").read_bytes())
    mapped = {}
    networks = defaultdict(set)
    for pid, v in inventory.items():
        if v[0] != state:
            continue
        l = listings.get(pid, {})
        for digest in v[6]:
            networks[digest].add((pid[:5], l.get("network_name"), l.get("network_id")))
    # The reconciliation table covers the active calculator, which may use
    # local 2027 identifiers. Review the actual 2026 catalog independently.
    for pid, names in (historical or {}).items():
        listing = listings.get(pid)
        if not listing or pid not in inventory:
            continue
        st, year, _, basis, _, _, digests, *_ = inventory[pid]
        if (
            st == state
            and re.fullmatch(r"[0-9]{5}" + state + r"[0-9]{7}", pid)
            and basis == listing["confidence"] == "exact"
            and listing["network_name"]
            and names == {listing["network_name"]}
            and pid in listing["evidence"]
            and (
                listing["network_basis"] == "2026 ID carryover"
                or listing["network_basis"] == listing["plan_year"] == year == "2026"
            )
        ):
            key = hashlib.sha256(
                encode(
                    [state, "2026", pid[:5], listing["network_name"], sorted(digests)]
                )
            ).hexdigest()[:20]
            mapped[2026, pid] = (key, basis, digests, listing["network_name"])
    for row in read("parity20/reconciled"):
        pid = row["hios_id"]
        if (
            row["state"] != state
            or not pid
            or pid not in listings
            or pid not in inventory
        ):
            continue
        l = listings[pid]
        st, year, _issuer, basis, _, _, digests, *_ = inventory[pid]
        if (
            year != row["year"]
            or st != state
            or l["plan_year"] != year
            or not l["network_name"]
            or not l["network_basis"].startswith(year)
            or not l["evidence"]
            or basis not in ("exact", "network-name match")
            or basis != l["confidence"]
            or row["assignment"] != basis
            or row["identity"] != "catalog HIOS"
            or row["calculator_id"] != pid
        ):
            continue
        if row["cms_network_id"] and l["network_id"] != row["cms_network_id"]:
            continue
        key = hashlib.sha256(
            encode(
                [
                    state,
                    year,
                    pid[:5],
                    l["network_id"],
                    l["network_name"],
                    sorted(digests),
                ]
            )
        ).hexdigest()[:20]
        mapped[int(year), pid] = (key, basis, digests, l["network_name"])
    return mapped, networks


def link_tables(db, state):
    cat = DEST / state
    idx = json.loads((DEST / "index.json").read_bytes())["states"][state]
    for name in ["counties.json", "catalog.parquet"]:
        if hashfile(cat / name) != idx["sha256"][name]:
            raise ValueError(name)
    locations = json.loads((cat / "counties.json").read_bytes())
    historical = defaultdict(set)
    for pid, name in db.execute(
        "select distinct plan_id,plan_json->>'network' from read_parquet(?) where year=2026",
        [str(cat / "catalog.parquet")],
    ).fetchall():
        historical[pid].add(name)
    mapped, networks = routes(state, historical)
    areas = []
    for fips, (county, region, key) in locations["counties"].items():
        for name in [state + "/" + key, state + "27/" + fips]:
            if name in locations["catalogs"]:
                areas.append((name, fips, county))
    db.execute(
        "create temp table areas(catalog varchar,county varchar,county_name varchar)"
    )
    db.executemany("insert into areas values(?,?,?)", areas)
    db.execute(
        "create temp table routes(year int, plan_id varchar, network varchar, evidence varchar, rate_network varchar)"
    )
    db.execute(
        "create temp table files(network varchar, digest varchar, snapshot date, scope varchar)"
    )
    records = []
    links = set()
    for (y, pid), (net, basis, digests, rate_network) in mapped.items():
        records.append((y, pid, net, basis, rate_network))
        for h in digests:
            if h in UNATTRIBUTED:
                continue
            if not (BASE / state / (h + ".parquet")).is_file():
                continue
            meta = json.loads((OUT / h / "meta.json").read_bytes())
            try:
                updated = date.fromisoformat(meta["last_updated_on"])
            except TypeError, ValueError:
                continue
            if updated > SNAPSHOT or (SNAPSHOT - updated).days > 365:
                continue
            if any(c["missing_rosters"] for c in meta["checks"]):
                continue
            scope = (
                "provider scope unverified"
                if len(networks[h]) > 1
                else "single network"
            )
            links.add((net, h, updated, scope))
    if records:
        db.executemany("insert into routes values(?,?,?,?,?)", records)
    if links:
        db.executemany("insert into files values(?,?,?,?)", sorted(links))
    db.execute(
        """create temp table plans as
      select county,county_name,year,plan_id,plan_json->>'name' as name,
         plan_json->>'issuer' as carrier, plan_json->>'metal' as metal,
         network,coalesce(rate_network,plan_json->>'network') as network_name,evidence,catalog,ordinal
      from read_parquet(?) join areas using(catalog)
      left join routes using(year,plan_id)""",
        [str(cat / "catalog.parquet")],
    )
    links.update(supplement(db, state, SNAPSHOT))
    return sorted({h for _, h, _, _ in links})


def existing_practices(db, state, scan):
    q = db.execute
    hashes = link_tables(db, state)
    if not hashes:
        raise ValueError("No qualified source")
    files = [str(BASE / state / (h + ".parquet")) for h in hashes]
    q(
        """create temp table raw as select *,left(parse_filename(filename),64) digest
       from read_parquet(?,filename=true)""",
        [files],
    )
    screen_practices(db, state, scan)


def screen_practices(db, state, scan):
    q = db.execute
    if state == "CA":
        q(
            """delete from raw where
          (digest=? and county not in (from unnest(?))) or
          (digest=? and county in (from unnest(?)))""",
            [KAISER_SC, SOUTH_CA, KAISER_NC, [*SOUTH_CA, "06107"]],
        )
    practice_labels(db, scan)
    q("""create temp table local_rates as
        with r as (select network,county,org,city,provider,code,role,modifier,basis,cents,
           snapshot,scope,size,digest from raw join files using(digest) join names using(practice)
           semi join plans using(network,county)
           where cents>=20 and regexp_matches(city,'[A-Za-z]') and not regexp_matches(city,'[0-9@]')
           qualify snapshot=max(snapshot) over(partition by network,county,org,code,role,modifier,basis)),
        presence as (select *,max(size) over(partition by county,org) peak from r)
        select * from presence where peak<20 or size*10>=peak""")
    q("""create temp table screened as
        with units as (select *,median(cents) over(partition by code,role,modifier,basis) midpoint
          from local_rates)
        select * exclude(midpoint) from units where cents between midpoint/5 and midpoint*3""")
    q("""create temp table providers as select county,org,
          (row_number() over(partition by county order by org)-1)::int provider_id,
          mode(provider order by provider) provider,mode(city order by city) city
          from screened group by county,org""")


def practice_labels(db, scan):
    q = db.execute
    q("create temp table names(practice varchar, provider varchar)")
    names = []
    for (raw,) in q("select distinct practice from raw order by practice").fetchall():
        name = web.tidy_name(raw)
        if not name or re.search(
            r"\d{6}|@|https?://|\b(vamc|unknown|null|redacted|n/a)\b|veterans",
            name,
            re.IGNORECASE,
        ):
            continue
        try:
            scan.string(name)
        except ValueError:
            continue
        names.append((raw, name))
    if names:
        db.executemany("insert into names values(?,?)", names)


def assemble(db, state, target, scan):
    q = db.execute
    existing_practices(db, state, scan)
    q("""create temp table prices as
         select code,network,county,provider_id,basis,role,modifier,
           list(distinct cents order by cents) cents, snapshot,
           if(bool_or(scope='provider scope unverified'),'provider scope unverified','single network') as scope,
           list(distinct digest order by digest) as sources
         from screened join providers using(county,org) group by all""")
    if not q("select count(*) from prices").fetchone()[0]:
        raise ValueError("No publishable rates")
    for (city,) in q("select distinct city from providers").fetchall():
        scan.string(city)
    for (code,) in q("select distinct code from prices").fetchall():
        if code not in CODES:
            raise ValueError(code)
    for table, columns, order in [
        ("prices", "*", "code,network,county,provider_id,basis,role,modifier"),
        ("plans", "*", "county,year,plan_id,ordinal"),
        ("providers", "* exclude(org)", "county,provider_id"),
    ]:
        path = target / (table + ".parquet")
        q(
            f"copy (select {columns} from {table} order by {order}) to ? (format parquet,compression zstd)",
            [str(path)],
        )
        if q(
            f"""select count(*) from ((select {columns} from {table} except all from read_parquet(?))
                union all (from read_parquet(?) except all select {columns} from {table}))""",
            [str(path), str(path)],
        ).fetchone()[0]:
            raise ValueError(table)
    return export(db, state, target, scan)


def export(db, state, target, scan):
    q = db.execute
    for name in ["prices", "plans", "providers"]:
        q(
            f"create temp table disk_{name} as from read_parquet(?)",
            [str(target / (name + ".parquet"))],
        )
    for table, keys in [
        ("plans", "network,county"),
        ("providers", "county,provider_id"),
    ]:
        if q(
            f"select count(*) from disk_prices anti join disk_{table} using({keys})"
        ).fetchone()[0]:
            raise ValueError("Orphan prices")
    site = target / "web"
    site.mkdir()

    def write(key, value):
        raw = encode(value)
        body = gzip.compress(raw, compresslevel=6, mtime=0)
        if gzip.decompress(body) != raw:
            raise ValueError(key)
        (site / (key + ".json.gz")).write_bytes(body)
        return hashlib.sha256(body).hexdigest()

    totals = {}
    for name in ("plans", "providers"):
        rows = [
            json.loads(s)
            for (s,) in q(f"select to_json(t) from disk_{name} t").fetchall()
        ]
        scan.walk(rows)
        totals[name] = [len(rows), write(name, rows)]
    codes = {}
    for code, n in q(
        "select code,count(*) from disk_prices group by code order by code"
    ).fetchall():
        rows = q(
            """select network,county,provider_id,basis,role,modifier,cents,cast(snapshot as varchar),scope,sources
          from disk_prices where code=? order by network,county,provider_id,basis,role,modifier""",
            [code],
        ).fetchall()
        if len(rows) != n:
            raise ValueError(code)
        codes[code] = [n, write(code, rows)]
    info = {
        "state": state,
        "catalog": VERSION,
        "as_of": SNAPSHOT.isoformat(),
        "tables": totals,
        "codes": codes,
        "columns": [
            "network",
            "county",
            "provider_id",
            "basis",
            "role",
            "modifier",
            "cents",
            "snapshot",
            "scope",
            "sources",
        ],
        "caveat": "Individual billing units. Network-name matches are inferred. Provider participation and plan benefits require confirmation. County estimates use practice ZIP areas. Missing prices are unknown.",
    }
    scan.walk(info)
    (site / "index.json").write_bytes(encode(info))
    return q("""select count(*),count(distinct code),count(distinct county),
       (select count(distinct plan_id) from disk_plans semi join disk_prices using(network,county))
       from disk_prices""").fetchone()


def build(state):
    if not re.fullmatch("[A-Z]{2}", state) or state == "WA":
        raise ValueError(state)
    with reservation(120_000_000_000, packaging=True):
        data_directory(CANDIDATES)
        scan = Scan(
            set(json.loads(Path("build/hf-wa/deny.json").read_bytes()))
            - {"gold", "lab"}
        )
        with (
            TemporaryDirectory(dir=CANDIDATES) as tmp,
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "12GB",
                    "temp_directory": tmp,
                    "max_temp_directory_size": "80GB",
                }
            ) as db,
        ):
            folder = Path(tmp) / state
            folder.mkdir()
            summary = assemble(db, state, folder, scan)
            version = hashfile(folder / "web/index.json")[:16]
            dest = data_directory(CANDIDATES / version) / state
            if not dest.exists():
                folder.rename(dest)
            print(state, summary, dest, flush=True)


if __name__ == "__main__":
    for state in sys.argv[1:]:
        build(state)

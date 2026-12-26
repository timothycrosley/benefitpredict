"""Private Texas ZIP-area references for screened product evidence only."""

import csv
import gzip
import hashlib
import io
import json
import re
import tempfile
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_choices as choices
from scripts.marketplace_bcbstx_overlap import META, PANELS, PANELS_SHA, role_pos
from scripts.marketplace_in_distance import digest
from scripts.marketplace_wellpoint_distance import PART, assemble, pinned_view
from scripts.national_distance import US
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

DAC = ROOT / "raw/parity20/mj5m-pzi6.csv"
DAC_SHA = "5069ba74f0926e08f838a363a8503db9e9c3ad6466d70484ea01285364914015"
SNAPSHOT = "2026-11-16"
DIRECTORY = "2026-12-07"


def store(label, data):
    packed = gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    require(len(packed) < 8_000_000, "Oversize ZIP cache")
    with reservation(8_000_000) as root:
        folder = Path(
            tempfile.mkdtemp(
                prefix="bcbstx-" + label + "-",
                dir=data_directory(root / "reports/national-discovery"),
            )
        )
        path = folder / "data.json.gz"
        path.write_bytes(packed)
        print(folder.name, hashfile(path), len(packed), flush=True)


def load(ref):
    folder, sha = ref
    path = META.parent / folder / "data.json.gz"
    require(hashfile(path) == sha, "BCBSTX cache drift")
    return json.loads(gzip.decompress(path.read_bytes()))


class Hashed(io.RawIOBase):
    def __init__(self, src):
        self.src = src
        self.sha = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, b):
        n = self.src.readinto(b)
        self.sha.update(memoryview(b)[:n])
        return n


def name(value):
    return re.sub("[^A-Z0-9]", "", value.upper())


def street(value):
    return " ".join(value.upper().split())


def collect(stream, targets):
    rows = csv.reader(stream)
    header = next(rows)
    fields = [
        "Facility Name",
        "org_pac_id",
        "adr_ln_1",
        "adr_ln_2",
        "ln_2_sprs",
        "City/Town",
        "State",
        "ZIP Code",
        "adrs_id",
    ]
    positions = [header.index(k) for k in fields]
    require(header[0] == "NPI", "DAC schema")
    sites = defaultdict(set)
    for row in rows:
        if not row or row[0] not in targets:
            continue
        org, pac, addr, suite, suppressed, city, state, z, site = (
            row[i] for i in positions
        )
        if not name(org):
            continue
        key = (row[0], name(org))
        # Include every site for this clinician and organization before state filtering.
        sites[key].add(
            (
                pac,
                state,
                z[:5],
                street(city),
                street(addr + " " + suite),
                site,
                suppressed.strip(),
            )
        )
    valid = []
    for (npi, org), locations in sites.items():
        if len(locations) != 1:
            continue
        ((pac, state, z, city, address, site, flag),) = locations
        if (
            pac
            and site
            and state == "TX"
            and z.isdigit()
            and len(z) == 5
            and city
            and address[:1].isdigit()
            and flag in ("", "N")
        ):
            valid.append((npi, org, z, city, address))
    return sorted(valid)


def project():
    targets = set()
    with (
        duckdb.connect(
            config={"threads": 1, "temp_directory": "", "memory_limit": "120MB"}
        ) as db,
        ExitStack() as stack,
    ):
        for tag in PANELS:
            path = META / (tag + "-evidence.json")
            require(hashfile(path) == PANELS_SHA[tag], "Panel drift")
            file = tag + "-supported.parquet"
            pinned_view(
                db,
                stack,
                tag,
                META / file,
                json.loads(path.read_bytes())["files"][file],
            )
            targets.update(
                n
                for (n,) in db.execute(
                    f"select distinct npi::varchar from {tag}"
                ).fetchall()
            )
    with DAC.open("rb") as f:
        raw = Hashed(f)
        with io.TextIOWrapper(
            io.BufferedReader(raw, 512000), encoding="utf-8-sig", newline=""
        ) as stream:
            rows = collect(stream, targets)
        require(raw.sha.hexdigest() == DAC_SHA, "DAC drift")
    print(len(targets), len(rows))
    store("dac", {"source": DAC_SHA, "panels": PANELS_SHA, "rows": rows})


PROJECTED = (
    "bcbstx-dac-_i1rpv1g",
    "56bb50ac029e1fa328819e60c3d3f53e866db1ad80c0d62c25b427a80ad9edef",
)


def locate(db, tag):
    # One distinct address in the entire TX panel, before matching the support shard.
    db.execute(
        """create or replace temp table locations as
        with sites as (
        select npi, min(postal) postal,min(city) city,min(address) address,min(shard) shard,
         min(as_of) as_of from directory where panel=? and kind='INDIVIDUAL'
         group by npi having count(distinct (city,address,postal,as_of))=1
        )
        select npi,postal,city,shard,as_of,practice,address
        from sites join dac using(npi,postal,city,address)""",
        [tag],
    )


def clean(db):
    # The physical site is only a reference for this clinician. Reject conflicting
    # billers at one display label, multiple practice addresses, and competing fees.
    db.execute("""create or replace temp table clean as
      with singleton as (
        select county,provider,city from witnesses group by all
        having count(distinct (provider_id,org))=1
      ), resolved as (
        select w.*,l.postal,l.address from witnesses w semi join singleton using(county,provider,city)
        left join locations l on l.npi=w.npi::varchar and l.shard=w.shard and l.as_of=w.as_of
         and l.city=upper(trim(w.city)) and l.practice=regexp_replace(upper(w.provider),'[^A-Z0-9]','','g')
      ), scoped as (
        select county,provider,city,code,role,min(postal) postal
        from resolved group by all
        having count(postal)=count(*) and count(distinct (postal,address,org,cents))=1
      ), bill as (
        select org,code,role from witnesses group by all having count(distinct cents)=1
      ), person as (
        select npi,code,role from witnesses group by all having count(distinct (cents,org))=1
      )
      select distinct w.*,s.postal from witnesses w join scoped s using(county,provider,city,role,code)
       semi join bill using(org,code,role) semi join person using(npi,code,role)
       where regexp_full_match(org,'t[0-9]{9}') and org<>'t000000000'""")


def panel(db, stack, tag):
    evidence = META / (tag + "-evidence.json")
    require(hashfile(evidence) == PANELS_SHA[tag], "Product drift")
    e = json.loads(evidence.read_bytes())
    folder, pin = choices.REPORTS[tag]
    report = META.parent / folder
    manifest = report / "manifest.json"
    require(hashfile(manifest) == pin, "Conflict report drift")
    m = json.loads(manifest.read_bytes())
    network, source = PANELS[tag][-2:]
    require(
        m["panel_hash"] == PANELS_SHA[tag]
        and m["source_sha"] == source
        and e["network"] == network == m["network"],
        "Wrong network",
    )
    for label, path, sha in [
        ("rejected", report / "rejected.parquet", m["files"]["rejected.parquet"]),
        *[
            (k, META / f"{tag}-{k}.parquet", e["files"][f"{tag}-{k}.parquet"])
            for k in ("supported", "catalog")
        ],
    ]:
        pinned_view(db, stack, label, path, sha)
    q = db.execute
    locate(db, tag)
    rules = [
        (c, r, p)
        for c, r, p in q(
            "select distinct code,role,service_codes from supported"
        ).fetchall()
        if "11" in role_pos(c, r, p)
    ]
    q(
        "create or replace temp table office(code varchar,role varchar,service_codes varchar)"
    )
    db.executemany("insert into office values(?,?,?)", rules)
    q("""create or replace temp table witnesses as
        select s.*,s.as_of::date directory_date,s.expires expiration_date,i.provider,i.city,i.org
        from supported s join idmap i using(county,provider_id) semi join office using(code,role,service_codes)""")
    clean(db)
    # Validate every display field including POS vector and expiration. Only the
    # screened relation supplies plans; a support witness cannot create a service.
    q(f"""create or replace temp table eligible as
       select distinct {choices.KEY},postal from clean anti join rejected using({choices.KEY})""")
    rows = q(
        f"""with screened as (
        select plan_id,{choices.KEY} from screen where state='TX' and year=2027 and network=?
        and source_sha=? and disclosure_level='product' and basis='negotiated' and modifier=''
        and billing_class='professional' and setting='outpatient' and expiration_date>=date '2027-01-01'
        and snapshot=?::date and directory_date=?::date
    ) select distinct county,plan_id,code,postal from screened join eligible using({choices.KEY})
     semi join catalog using(plan_id,county) order by all""",
        [network, source, SNAPSHOT, DIRECTORY],
    ).fetchall()
    stats = {
        t: q("select count(*) from " + t).fetchall()[0][0]
        for t in ("witnesses", "locations", "clean", "eligible")
    }
    print(tag, stats, len(rows), flush=True)
    return rows


def extract():
    dac = load(PROJECTED)
    require(
        dac["source"] == DAC_SHA and dac["panels"] == PANELS_SHA, "Wrong physician file"
    )
    data = {}
    config = {
        "threads": 1,
        "memory_limit": "335MB",
        "temp_directory": "",
        "preserve_insertion_order": False,
    }
    with duckdb.connect(config=config) as db, ExitStack() as stack:
        require(
            hashfile(META / "BFT-evidence.json") == PANELS_SHA["BFT"],
            "BFT receipt drift",
        )
        e = json.loads((META / "BFT-evidence.json").read_bytes())
        pinned_view(db, stack, "idmap", choices.IDENTITY, e["identity"])
        pinned_view(
            db,
            stack,
            "directory",
            Path(e["directory"]) / "directory.parquet",
            e["directory_sha256"],
        )
        pinned_view(
            db, stack, "screen", PART / "TX/participation.parquet", choices.PARENT
        )
        db.execute(
            "create temp table dac(npi varchar,practice varchar,postal varchar,city varchar,address varchar)"
        )
        db.executemany("insert into dac values(?,?,?,?,?)", dac["rows"])
        for tag in PANELS:
            data[tag] = panel(db, stack, tag)
    return data


def save():
    rows = extract()
    centers = {
        c: hashfile(US / "places/centers" / (c + ".json"))
        for c in sorted({r[0] for panel_rows in rows.values() for r in panel_rows})
    }
    store(
        "matched",
        {
            "centers": centers,
            "rows": rows,
            "panels": PANELS_SHA,
            "dac": DAC_SHA,
            "screen": choices.PARENT,
            "projection": PROJECTED[1],
        },
    )


def mapped(rows, points):
    units = defaultdict(set)
    for county, plan, code, postal in rows:
        require(county.startswith("48") and plan.startswith("33602TX"), "Non-TX record")
        if postal in points[county]:
            units[county, plan, code].add(postal)
    bindings = {}
    indexes = {}
    for (county, plan, code), zips in sorted(units.items()):
        subset = tuple(sorted(zips))
        bindings.setdefault(county, {}).setdefault(plan, {})[code] = indexes.setdefault(
            subset, len(indexes)
        )
    data = {"sets": [list(s) for s in indexes], "bindings": bindings}
    return assemble(data, points)


def build(tag, inventory=None):
    data = load(CACHE)
    require(
        data["panels"] == PANELS_SHA
        and data["dac"] == DAC_SHA
        and data["screen"] == choices.PARENT
        and data["projection"] == PROJECTED[1],
        "Source mismatch",
    )
    rows = data["rows"][tag]
    # Mixed professional and institutional directory dates in this county-code.
    rows = [r for r in rows if (tag, r[0], r[2]) != ("BAV", "48201", "J1756")]
    points = {}
    for c in {r[0] for r in rows}:
        path = US / "places/centers" / (c + ".json")
        require(hashfile(path) == data["centers"][c], "ZIP references changed")
        points[c] = json.loads(path.read_bytes())
    counties, counts = mapped(rows, points)
    require(0 < counts["units"] <= len(rows), "Empty ZIP panel")
    result = {
        "schema": "bcbstx-zcta-v1",
        "network": PANELS[tag][-2],
        "source_sha": PANELS[tag][-1],
        "snapshot": SNAPSHOT,
        "directory_date": DIRECTORY,
        "evidence_sha256": digest([tag, data]),
        "counties": counties,
        "counts": counts,
        "method": "Approximate straight-line miles between Census ZIP area reference points, rounded to 0.1 mile. Same area has no mileage estimate.",
        "scope": "Historical "
        + PANELS[tag][2]
        + " professional office evidence inferred at product level. The directory and CMS practice record agree on the clinician’s address. The service location, travel distance, current price and appointment availability remain unverified.",
    }
    if inventory is not None:
        verify(inventory, {tag: result})
    return result


CACHE = (
    "bcbstx-matched-aceayoqb",
    "c9672189089932e9fea1f76588a3c30cc4007ee799ee9b982322f2be87fc4096",
)
PRODUCT_SQL = """select u.county,u.plan,u.code,u.network,u.sha,u.snapshot,u.directory_date
from product_unit u join rate_overlap_hold h
on h.state=u.state and h.plan_id=u.plan and h.county=u.county and h.network=u.network
where u.state='TX' and u.plan like '33602TX%' and u.basis='negotiated' and u.price_links>0"""
DIRECT_SQL = """select county,plan,code,sha,snapshot,directory_date
from verified_unit where state='TX' and plan like '47501TX%' and basis='fee schedule'
and billing_class='professional' and price_links>0"""


def verify(db, panels):
    direct = set()
    inferred = set()
    for tag, p in panels.items():
        keys = direct if tag == "Wellpoint" else inferred
        network = () if tag == "Wellpoint" else (p["network"],)
        for county, item in p["counties"].items():
            for plan, codes in item["plans"].items():
                for code in codes:
                    keys.add(
                        (
                            county,
                            plan,
                            code,
                            *network,
                            p["source_sha"],
                            p["snapshot"],
                            p["directory_date"],
                        )
                    )
    for wanted, sql in [(direct, DIRECT_SQL), (inferred, PRODUCT_SQL)]:
        if wanted:
            for r in db.execute(sql):
                wanted.discard(tuple(r))
            require(not wanted, f"Missing Texas ZIP evidence for {len(wanted)} units")


def combine(panels):
    sources = {}
    mapping = {}
    counties = {}
    for tag, p in panels.items():
        sources[tag] = {
            k: p[k]
            for k in (
                "source_sha",
                "snapshot",
                "directory_date",
                "evidence_sha256",
                "scope",
                "network",
            )
            if k in p
        }
        for county, item in p["counties"].items():
            merged = counties.setdefault(
                county, {"plans": {}, "origins": {}, "panel_by_plan": {}}
            )
            for plan, codes in item["plans"].items():
                require(mapping.setdefault(plan, tag) == tag, "Overlapping plan panels")
                merged["plans"][plan] = codes
                merged["panel_by_plan"][plan] = tag
            origins = merged["origins"]
            require(
                not origins or origins.keys() == item["origins"].keys(),
                "Origin conflict",
            )
            for z, distances in item["origins"].items():
                shared = origins.setdefault(z, {})
                for dest, d in distances.items():
                    require(shared.setdefault(dest, d) == d, "ZIP reference conflict")
    units = sum(len(codes) for c in counties.values() for codes in c["plans"].values())
    require(
        units == sum(p["counts"]["units"] for p in panels.values()), "TX unit drift"
    )
    return {
        "schema": "tx-zcta-v2",
        "plan_sources": mapping,
        "sources": sources,
        "counties": counties,
        "method": panels["Wellpoint"]["method"],
        "evidence_sha256": digest([sources, mapping]),
        "counts": {
            "units": units,
            "plan_counties": sum(len(c["plans"]) for c in counties.values()),
            "counties": len(counties),
            "plans": len(mapping),
        },
    }


def merge(wellpoint, inventory):
    panels = {"Wellpoint": wellpoint, **{tag: build(tag) for tag in PANELS}}
    result = combine(panels)
    require(
        all(
            plan.startswith("47501TX" if tag == "Wellpoint" else "33602TX")
            for plan, tag in result["plan_sources"].items()
        ),
        "Unexpected TX issuer",
    )
    verify(inventory, panels)
    return result

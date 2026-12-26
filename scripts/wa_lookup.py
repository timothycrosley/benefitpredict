"""Local-only 2026 Washington billing group index. Run as a module."""

import gzip
from collections import Counter
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile

import duckdb

import hashlib

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
from benefitpredict.regions.wa.county_rates import CountyBook
from benefitpredict.regions.wa.king import prices as web
from benefitpredict.regions.wa.king.networks import needs_referral, out_of_network
from scripts.wa_storage import ROOT, batch

D = ROOT / "staging/wa-lookup-2026"
BASE = Path("build/offline")
OUT = D / "lookup"
CAT = BASE / "2026.12.14.1/benefitpredict_data_wa-2026.12.14.1-py3-none-any.whl"


def scope():
    if (
        digest(CAT)
        != "e42109dcd740d40f8c26add25ddc4a8da60d2b7a08c79fab56d74a7af708a90d"
    ):
        raise ValueError("Catalog identity")
    with ZipFile(CAT) as z:
        a = json.loads(z.read("benefitpredict_data_wa/index.json"))
    plans = {}
    sources = {}
    for p in a["catalog"]["plans"]:
        if p["year"] != 2026:
            continue
        for key, match in a["coverage"]["2026:" + p["id"]]["matches"].items():
            s = a["sources"][key]
            if match != "verified" or s["scope"] != "medical":
                continue
            net = p["network"]
            if (
                p["id"] in plans
                or net not in s["routes"]
                or p["id"] not in s["products"]
            ):
                raise ValueError(p["id"])
            plans[p["id"]] = {
                "name": p["name"],
                "network": net,
                "counties": p["counties"],
            }
            obj = {
                "id": key,
                "label": p["network_name"],
                "date": s["header"]["last_updated_on"],
                "roster": a["provider_filters"].get(net),
                "sha256": s["sha256"],
                "source_id": s["source_id"],
            }
            if sources.setdefault(net, obj) != obj:
                raise ValueError(net)
    if (len(plans), len(sources)) != (48, 8):
        raise ValueError("Review annual routing")
    return plans, sources


def paths(s):
    (folder,) = BASE.glob("*/lake/objects/WA/" + s["source_id"])
    return folder


def prepare(db, sources):
    for net, s in sources.items():
        src = paths(s)
        manifest = src.parents[2] / "snapshots" / (src.parents[3].name + ".json")
        (p,) = [
            p
            for p in json.loads(manifest.read_bytes())["partitions"]
            if p["source_id"] == s["source_id"]
        ]
        if p["sha256"] != s["sha256"]:
            raise ValueError(net)
        for f in ("providers", "links", "prices"):
            if digest(src / (f + ".parquet")) != p["files"][f]["sha256"]:
                raise ValueError(f)
        folder = D / ("kc_" + net)
        folder.mkdir(exist_ok=True)
        db.execute(
            f"""copy (select substr(ref,2)::bigint provider_group_id,tin,business_name,npi
         from '{src}/providers.parquet' where ? is null or list_contains(cast(networks as varchar[]),?))
         to '{folder}/providers.parquet' (format parquet)""",
            [s["roster"], s["roster"]],
        )
        db.execute(f"""create or replace temp table keys as select distinct local_set,substr(ref,2)::bigint pg from '{src}/links.parquet'
            semi join (select distinct 'r'||provider_group_id as ref from '{folder}/providers.parquet') using(ref)""")
        db.execute(f"""copy keys to '{folder}/keys.parquet' (format parquet)""")
        db.execute(f"""copy (select billing_code code,upper(code_type) sys,lower(rate_type) typ,lower(billing_class) cls,modifiers mods,service_codes pos,
            amount::double price,local_set,quality from '{src}/prices.parquet' semi join keys using(local_set)
            where amount >= {web._MIN_RATE} and lower(rate_type) not in {web._DOLLAR_TYPES})
            to '{folder}/rates.parquet' (format parquet,compression zstd)""")
        print(
            net,
            db.execute(
                f"select sys,count(*),count(distinct code) from '{folder}/rates.parquet' group by 1 order by 2 desc"
            ).fetchall(),
            flush=True,
        )


def main():
    plans, sources = scope()
    with batch(180_000_000_000):
        if D.resolve() != D or D.is_mount():
            raise ValueError("pilot path")
        with duckdb.connect(
            config={
                "threads": 10,
                "memory_limit": "36GB",
                "temp_directory": str(D / "spill"),
                "max_temp_directory_size": "110GB",
            }
        ) as db:
            if sys.argv[1] == "prepare":
                prepare(db, sources)
            else:
                run(db, plans, sources)


# Extensions for the pilot. Use the website's practice thresholds for each
# specialty and leave unmapped codes without prices rather than treating all
# billing groups as qualified. These are screening rules, not clinical facts.
EXTRA = {
    "facility": ("282N", "283Q", "283X", "2843"),
    "surgery": ("2086", "261QA19", "282N"),
    "anesthesia": ("207L", "3675", "282N"),
    "ent": ("207Y", "282N"),
    "eye": ("207W", "152W", "261QV0"),
    "neuro": ("2084N", "207T", "282N"),
    "lung": ("207RP1", "282N"),
    "urology": ("2088", "282N"),
    "injection": ("282N", "261Q", "207Q", "207R", "363L"),
    "infusion": ("207RH", "207RX", "261Q", "282N"),
    "radiation": ("2085R0001", "2085R01", "282N"),
    "transport": ("3416",),
    "hearing": ("231H", "2376", "207Y"),
    "speech": ("235Z", "261QR04"),
    "ot": ("225X", "261QR04"),
    "home": ("251E", "3140"),
    "nutrition": ("133V",),
}
ALLCAT = {c for s in web.SERVICES for c, _ in s.codes}


def rules(system, code):
    if system in ("MS-DRG", "APC", "RC"):
        return [
            (
                "facility",
                "",
                ("21",)
                if system == "MS-DRG"
                else ("19", "22", "24")
                if system == "APC"
                else ("19", "21", "22", "24"),
            )
        ]
    if system == "HIPPS":
        return [("home", "", ("12", "31", "32"))]
    if system not in ("CPT", "HCPCS"):
        return []
    if code in ALLCAT:
        return sorted(
            {
                (s.who, s.modifier, s.pos)
                for s in web.SERVICES
                if s.listed and code in dict(s.codes)
            }
        )
    office = ("11",)
    surgical = ("11", "19", "21", "22", "24")
    if re.fullmatch("[0-9]{5}", code):
        n = int(code)
        for lo, hi, who, places in [
            (100, 1999, "anesthesia", surgical),
            (10000, 17999, "skin", office),
            (19000, 19999, "surgery", surgical),
            (20000, 29999, "ortho", surgical),
            (30000, 31999, "ent", surgical),
            (32000, 32999, "lung", surgical),
            (33000, 39999, "surgery", surgical),
            (40000, 42999, "surgery", surgical),
            (43000, 47999, "gi", surgical),
            (48000, 49999, "surgery", surgical),
            (50000, 55999, "urology", surgical),
            (56000, 59999, "obgyn", surgical),
            (60000, 60999, "surgery", surgical),
            (61000, 64999, "neuro", surgical),
            (65000, 68999, "eye", surgical),
            (69000, 69999, "ent", surgical),
            (76500, 76999, "ultrasound", office),
            (77061, 77067, "mammo", office),
            (77200, 77799, "radiation", ("11", "22")),
            (70000, 79999, "imaging", office),
            (80000, 89999, "lab", ("81", "11")),
            # Specific role takes precedence over the broad injection family.
            # A taxonomy match alone cannot establish a standalone service.
            (90785, 90785, "mental", office),
            (90200, 90789, "injection", office),
            (90790, 90899, "mental", office),
            (90900, 90999, "facility", ("65", "22")),
            (91000, 91299, "gi", ("11", "19", "22", "24")),
            (92000, 92499, "eye", office),
            (92500, 92509, "speech", office),
            (92510, 92799, "hearing", office),
            (93300, 93399, "echo", office),
            (92900, 93999, "cardio", office),
            (94000, 94999, "lung", office),
            (95000, 95199, "allergy", office),
            (95800, 95811, "sleep", office),
            (95700, 96099, "neuro", office),
            (96100, 96199, "mental", office),
            (96300, 96999, "infusion", ("11", "19", "22")),
            (97165, 97168, "ot", office),
            (97000, 97799, "pt", office),
            (97802, 97804, "nutrition", office),
            (97810, 97814, "acupuncture", office),
            (98940, 98943, "chiro", office),
            (99202, 99215, "primary", office),
            (99381, 99397, "primary", office),
            (99401, 99404, "primary", office),
        ]:
            if lo <= n <= hi:
                return [(who, "", places)]
    if re.fullmatch(r"\d{4}U", code):
        return [("lab", "", ("81", "11"))]
    if re.fullmatch("[A-Z][0-9]{4}", code):
        if code[0] in "EK":
            return [("dme", m, ("12", "11")) for m in ("NU", "RR")]
        if code[0] == "L":
            return [("brace", "NU", ("12", "11"))]
        if code.startswith("A0"):
            return [("transport", "", ("41", "42"))]
        if code.startswith("A70"):
            return [("cpap", "NU", ("12", "11"))]
        if code[0] in "AB":
            return [("dme", "", ("12", "11"))]
        if code[0] == "J":
            return [("injection", "", ("11", "19", "22"))]
        if code[0] == "C":
            return [("facility", "", ("19", "22", "24"))]
        if code.startswith("V2"):
            return [("eye", "", office)]
        if code.startswith("V5"):
            return [("hearing", "", office)]
    return []


class Book(CountyBook):
    def _sources(self, carrier):
        return [D / ("kc_" + carrier)]

    def _apply_network_exclusions(self):
        gone = [
            (org, net)
            for org, c in self.clinics.items()
            if org.startswith("King|")
            for net in self.sources
            if out_of_network(net, c["name"])
        ]
        if gone:
            self.con.executemany("delete from g where org=? and carrier=?", gone)


def roster(db, sources):
    web.WHO.update(EXTRA)
    book = Book.__new__(Book)
    book.sources = tuple(sources)
    book.con = db
    book._practices = {}
    db.execute(f"create table reg as from '{D}/registry.parquet'")
    book._load_groups()
    book._name_clinics()
    book._drop_unlikely_networks()
    suppliers = {
        r[0]
        for r in db.execute(
            """select distinct org from g join (select npi from reg where kind='2' and regexp_matches(tax,'332B|335E|3336|261QS12')) using(npi)"""
        ).fetchall()
    }
    db.execute(
        "create table clinics(org varchar, county varchar, label varchar,city varchar, size integer,equipment boolean,locations integer)"
    )
    rows = []
    for org, c in sorted(book.clinics.items()):
        if not c["sites"] or not c["king"]:
            continue
        county = org.split("|")[0]
        z, _, city = max(c["sites"], key=lambda t: (c["sites"][t], t))
        offices = {(zip5, addr.upper()): town for zip5, addr, town in c["offices"]}
        if len(offices) > 1:
            # A multi-office group is shown in the city with most of its offices, not its busiest address.
            towns = Counter(offices.values())
            city = max(towns, key=lambda t: (towns[t], sum(n for s, n in c["sites"].items() if s[2] == t), t))
        name = c["name"]
        if name.startswith("Medical group at "):
            name = f"Unnamed medical group · {city.title()} {z}"
        rows.append(
            (
                org,
                county,
                name,
                city.title(),
                len(c["people"]) + sum(c["orgs"].values()),
                bool(c["national"] or org in suppliers or len(c["people"]) <= 12),
                len(offices),
            )
        )
    db.executemany("insert into clinics values (?,?,?,?,?,?,?)", rows)
    db.execute(f"copy clinics to '{D}/clinics.parquet' (format parquet)")
    for who in web.WHO:
        allowed = sorted(book.practices(who))
        sql = web._taxonomy_sql(who, "r.tax")
        db.execute(
            f"""copy (select distinct g.carrier net,pg,g.org,g.npi from g join reg r using(npi)
            semi join (select unnest(?::varchar[]) org) ok on ok.org=g.org
            where {sql} or g.org in (select unnest(?::varchar[]))) to '{D}/who-{who}.parquet' (format parquet)""",
            [allowed, sorted(book._sleep_clinics(who))],
        )
        print(who, len(allowed), flush=True)


def compute(db, plans, sources):
    db.execute(f"""create table roster as select replace(parse_filename(filename,true),'who-','') who,net,pg,org,npi
      from read_parquet('{D}/who-*.parquet',filename=true)""")
    db.execute(f"""create table clinics as from '{D}/clinics.parquet'""")
    db.execute("create table markets(net varchar,county varchar)")
    db.executemany(
        "insert into markets values (?,?)",
        sorted({(p["network"], c) for p in plans.values() for c in p["counties"]}),
    )
    for net in sources:
        folder = D / ("kc_" + net)
        output = D / (net + ".pq")
        if output.exists():
            continue
        print("joining", net, flush=True)
        db.execute(f"create or replace view rates as from '{folder}/rates.parquet'")
        db.execute(
            "create or replace temp table mapping(code varchar,sys varchar,who varchar,mode varchar,places varchar)"
        )
        mapping = [
            (c, t, who, mode, ",".join(pos))
            for c, t in db.execute("select distinct code,sys from rates").fetchall()
            for who, mode, pos in rules(t, c)
        ]
        db.executemany("insert into mapping values (?,?,?,?,?)", mapping)
        combos = db.execute("select distinct mods,pos from rates").fetchall()
        choices = []
        for m, pos in combos:
            for mode, places in sorted({(x[-2], x[-1]) for x in mapping}):
                rank = web._modifier_rank(",".join(json.loads(m or "[]")), mode)
                if rank is not None and web._pos_ok(
                    ",".join(json.loads(pos or "[]")), tuple(places.split(","))
                ):
                    choices.append((m, pos, mode, places, rank))
        db.execute(
            "create or replace temp table combos(mods varchar,pos varchar,mode varchar,places varchar,priority int)"
        )
        db.executemany("insert into combos values (?,?,?,?,?)", choices)
        db.execute(f"""create or replace temp table acceptable as
          select local_set,code,sys,typ,who,mapping.mode,price,priority+if(cls='institutional',{0 if net == "uhc" else 10},0) as target
          from rates r join mapping using(code,sys) join combos c on c.mode=mapping.mode and c.places=mapping.places and c.mods is not distinct from r.mods and c.pos is not distinct from r.pos""")
        # Count qualifying NPIs once per provider group, then attach the counts to
        # the rate sets that reference a single group (most of them). Sets that
        # span several groups keep the exact distinct-NPI count. Same result as
        # joining every set to the roster, without the per-NPI fan-out that a
        # file with millions of single-group sets (Molina) would cause.
        db.execute(
            f"""create or replace temp table set_groups as
         select local_set,list(distinct pg) pgs from '{folder}/keys.parquet' group by local_set"""
        )
        db.execute(
            """create or replace temp table group_weights as
         select pg,who,org,least(50,count(distinct npi))::integer w from roster where net=? group by all""",
            [net],
        )
        db.execute(
            """create or replace temp table weights as
         select s.local_set,g.who,g.org,g.w from set_groups s join group_weights g on g.pg=s.pgs[1] where len(s.pgs)=1
         union all
         select s.local_set,r.who,r.org,least(50,count(distinct r.npi))::integer w
         from (select local_set,unnest(pgs) pg from set_groups where len(pgs)>1) s join roster r using(pg)
         where r.net=? group by all""",
            [net],
        )
        print(
            net,
            db.execute(
                "select (select count(*) from acceptable),count(*) from weights"
            ).fetchall(),
            flush=True,
        )
        # Keep one entry per raw price and group. Weight by qualifying NPIs
        # across every matching reference, capping each term as the site does.
        db.execute("""create or replace temp table ranked as
            with pairs as (select code,sys,typ,who,mode,org,target,price,sum(w)::bigint w
            from acceptable join weights using(local_set,who) group by all)
            select * from pairs qualify target=min(target) over(partition by code,sys,typ,who,mode,org)""")
        db.execute(f"""copy (
          with counts as (select *,sum(w) over win cum,sum(w) over base total from ranked
            window base as (partition by code,sys,typ,who,mode,org),win as (base order by price rows unbounded preceding)),
          values_at_middle as (select code,sys,typ,who,mode,org,
             min(price) filter(cum>=(total+1)//2) lo,min(price) filter(cum>=total//2+1) hi from counts group by all)
          select *, '{net}' net from values_at_middle
        ) to '{output}.partial' (format parquet,compression zstd)""")
        output.with_suffix(".pq.partial").rename(output)


def run(db, plans, sources):
    if sys.argv[1] == "roster":
        roster(db, sources)
    elif sys.argv[1] == "compute":
        compute(db, plans, sources)
    else:
        export(db, plans, sources)


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def emit(data):
    code, rows = data
    if not re.fullmatch("[A-Z0-9_]{1,16}", code):
        raise ValueError("Invalid code")
    groups = {}
    for net, county, label, city, system, kind, who, mode, cents in rows:
        groups.setdefault(net, {}).setdefault(county, []).append(
            [label, city, system, kind, who, mode, cents, needs_referral(net, label)]
        )
    blob = gzip.compress(
        encode({"code": code, "networks": groups}), compresslevel=6, mtime=0
    )
    file = OUT / "codes" / (code + ".json.gz")
    file.write_bytes(blob)
    return code, len(blob), len(rows)


def export(db, plans, sources):

    if {f.stem for f in D.glob("*.pq")} != sources.keys():
        raise ValueError("Incomplete network set")
    OUT.mkdir(exist_ok=True)
    (OUT / "codes").mkdir(exist_ok=True)
    db.execute("create table markets(net varchar,county varchar)")
    db.executemany(
        "insert into markets values (?,?)",
        sorted({(p["network"], c) for p in plans.values() for c in p["counties"]}),
    )
    screen(db, D)
    export_screened(db, plans, sources)


def screen(db, D):
    # Follow Python's round(x,2) for per-group medians including half cents.
    vals = db.execute(
        f"select distinct (lo+hi)/2 from read_parquet('{D}/*.pq')"
    ).fetchall()
    db.execute(
        "create table money as select unnest(?::double[]) as val,unnest(?::bigint[]) as cents",
        [[v for (v,) in vals], [round(round(v, 2) * 100) for (v,) in vals]],
    )
    db.execute(f"""create table raw as select code,sys,net,org,who,typ,mode,cents
        from read_parquet('{D}/*.pq') join money on (lo+hi)/2=money.val""")
    print("raw", db.execute("select count(*) from raw").fetchall(), flush=True)
    db.execute(f"""create table keep as
        with screened as (select *,median(cents) over(partition by code,sys,typ,who,mode,starts_with(org,'King|')) middle from raw)
        select code,net,county,label,city,sys,typ,who,mode,cents from screened join '{D}/clinics.parquet' using(org)
        semi join markets using(net,county)
        where cents between middle/5 and middle*3 and (equipment or who not in ('dme','brace','cpap'))
        qualify row_number() over(partition by code,sys,net,county,lower(label),typ,who,mode order by size desc,org desc)=1""")
    print(
        "keep",
        db.execute(
            "select count(*),count(distinct code),count(distinct county) from keep"
        ).fetchall(),
        flush=True,
    )
    print(
        db.execute(
            "select net,count(*),count(distinct code) from keep group by all"
        ).fetchall(),
        flush=True,
    )


def export_screened(db, plans, sources):
    import statistics
    from concurrent.futures import ThreadPoolExecutor
    from itertools import groupby

    catalog = {
        "format": 1,
        "year": 2026,
        "state": "WA",
        "confidence": "verified",
        "plans": plans,
        "networks": sources,
        "catalog_codes": sorted(ALLCAT),
    }
    (OUT / "plans.json").write_bytes(encode(catalog))

    def jobs():
        cur = db.execute(
            "select * from keep order by code,net,county,cents,label,city,sys,typ,who,mode"
        )

        def records():
            while chunk := cur.fetchmany(25000):
                yield from chunk

        for code, rows in groupby(records(), lambda r: r[0]):
            yield code, [row[1:] for row in rows]

    with ThreadPoolExecutor(max_workers=6) as pool:
        sizes = {c: (b, n) for c, b, n in pool.map(emit, jobs(), buffersize=20)}
    (OUT / "sizes.json.gz").write_bytes(gzip.compress(encode(sizes), mtime=0))
    seq = sorted(b for b, _ in sizes.values())
    peak = max(sizes, key=lambda k: sizes[k][0])
    stats = {
        "codes": len(seq),
        "rows": sum(n for _, n in sizes.values()),
        "bytes": sum(seq),
        "median": statistics.median(seq),
        "mean": statistics.mean(seq),
        "p95": seq[int(0.95 * len(seq))],
        "largest": peak,
        "maximum": sizes[peak][0],
        "website": len(set(sizes) & ALLCAT),
    }
    (D / "stats.json").write_bytes(encode(stats))
    print(stats, flush=True)


if __name__ == "__main__":
    main()

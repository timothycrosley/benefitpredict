"""Local WA provider build. Never use the product-level network rollups for prices."""

import argparse
import csv
import gzip
import hashlib
import json
import os
import shutil
from collections import defaultdict
from itertools import groupby
from pathlib import Path

import duckdb

from scripts import wa_lookup as wa
from scripts.rc_sources import BASE, REVS, guard, sources
from scripts.wa_scan import BILLING

REGISTRY = wa.D / "registry.parquet"
OUT = BASE / "candidate"
WEB = OUT / "r2/releases/wa-workplace-providers-2026.10.1/WA"
HF = OUT / "hf/WA"
OPTIONS = "(format parquet, compression zstd, compression_level 13, dictionary_size_limit 1048576)"


def check():
    guard()
    if BASE.resolve() != BASE or shutil.disk_usage(BASE).free < 650_000_000_000:
        raise RuntimeError("Check provider staging and free space")


def connect():
    check()
    return duckdb.connect(
        config={
            "threads": 8,
            "memory_limit": "32GB",
            "temp_directory": str(BASE / f"spill-{os.getpid()}"),
            "max_temp_directory_size": "110GB",
            "preserve_insertion_order": False,
        }
    )


def roster(payer):
    folder = BASE / payer
    work = folder / "work"
    work.mkdir(exist_ok=True)
    dest = work / ("kc_" + payer)
    dest.mkdir(exist_ok=True)
    with connect() as db:
        # Marketplace uses integer PG references and string NPIs. Do not expose
        # tax identifiers, individual NPI lists or addresses in either package.
        db.execute(f"""copy (select distinct pg_id, dense_rank() over(order by pg_id) pg
            from '{folder}/pg_npi.parquet') to '{work}/pg.parquet' (format parquet);
            copy (select pg provider_group_id, npi::varchar npi,
              if(tin_type='ein',tin_value,null) tin, business_names[1] business_name
              from '{folder}/pg_npi.parquet' join '{work}/pg.parquet' using(pg_id)
              join '{folder}/provider_group.parquet' using(pg_id))
              to '{dest}/providers.parquet' (format parquet)""")
        shutil.copyfile(REGISTRY, work / "registry.parquet")
        old = wa.D
        try:
            wa.D = work
            wa.roster(db, [payer])
        finally:
            wa.D = old
        db.execute(f"""copy (select *, row_number() over(order by county,lower(label),org)::integer pid
           from '{work}/clinics.parquet') to '{work}/directory.parquet' (format parquet)""")


def prepare_weights(db, folder):
    work = folder / "work"
    db.execute(f"""create temp table links as
       select distinct ps_id, pg from '{folder}/ps_pli.parquet'
       join (select pli_id,pg from '{folder}/pli_pg.parquet' join '{work}/pg.parquet' using(pg_id)) using(pli_id);
       create temp table qualified as
       select pg, pid, replace(parse_filename(roster.filename,true),'who-','') who, npi
       from read_parquet('{work}/who-*.parquet',filename=true) roster
       join '{work}/directory.parquet' using(org)
       where equipment or replace(parse_filename(roster.filename,true),'who-','') not in ('dme','brace','cpap');
       create temp table grouped as select ps_id, count(*) n, min(pg) pg from links group by ps_id;
       copy (select ps_id, who, pid, w from grouped join
         (select pg, who, pid, least(50,count(distinct npi))::utinyint w from qualified group by all)
         using(pg) where n=1
         union all
         select ps_id, who, pid, least(50,count(distinct npi))::utinyint w
         from links semi join (from grouped where n>1) using(ps_id) join qualified using(pg) group by all)
       to '{work}/weights.parquet' (format parquet,compression zstd)""")


def mapping(db, folder):
    # Enforce the same code families and modifier/place ranks as Marketplace.
    db.execute(f"""create table codes as select distinct code_id, upper(billing_code_type) sys,
        upper(billing_code) bill from '{folder}/code.parquet'
        where lower(negotiation_arrangement)='ffs' and upper(billing_code_type) in ('CPT','HCPCS','MS-DRG')""")
    rules = []
    for system, bill in db.execute("select distinct sys,bill from codes").fetchall():
        if not bill:
            continue
        code = "MS-DRG-" + bill.zfill(3) if system == "MS-DRG" else bill
        if BILLING.fullmatch(code) and not code.startswith("D"):
            for who, mode, pos in wa.rules(system, bill):
                rules.append((system, bill, code, who, mode, ",".join(pos)))
    db.execute(
        """create table rules as select unnest(?::varchar[]) sys,unnest(?::varchar[]) bill,
       unnest(?::varchar[]) code,unnest(?::varchar[]) who,unnest(?::varchar[]) as mode,
       unnest(?::varchar[]) places""",
        list(zip(*rules)),
    )
    db.execute(f"""create table terms as select pt_id,coalesce(nullif(lower(negotiated_type),''),'unspecified') basis,
        rate_e4, lower(billing_class) cls,
        coalesce(array_to_string(billing_code_modifier,','),'') mods,
        coalesce(array_to_string(service_code,','),'') pos
        from '{folder}/price_term.parquet' where rate_e4>=2000 and
        coalesce(lower(negotiated_type),'') not in {wa.web._DOLLAR_TYPES}""")
    choices = []
    options = sorted({r[-2:] for r in rules})
    for mods, pos in db.execute("select distinct mods,pos from terms").fetchall():
        for mode, places in options:
            rank = wa.web._modifier_rank(mods, mode)
            if rank is not None and wa.web._pos_ok(pos, tuple(places.split(","))):
                choices.append((mods, pos, mode, places, rank))
    db.execute(
        """create table choices as select unnest(?::varchar[]) mods,unnest(?::varchar[]) pos,
         unnest(?::varchar[]) as mode,unnest(?::varchar[]) places,unnest(?::integer[]) priority""",
        list(zip(*choices)),
    )
    if folder.name == "aetna":
        db.execute(f"""create temp table wa_sets as select distinct ps_id from '{folder}/ps_pli.parquet';
            create temp table lists as select distinct pli_id,pg from '{folder}/pli_pg.parquet'
                join '{folder}/work/pg.parquet' using(pg_id);
            create temp table qualified as select distinct pli_id,pid,npi,
                replace(parse_filename(r.filename,true),'who-','') who
                from read_parquet('{folder}/work/who-*.parquet',filename=true) r
                join lists using(pg) join '{folder}/work/directory.parquet' using(org)
                where equipment or replace(parse_filename(r.filename,true),'who-','') not in ('dme','brace','cpap')""")
    else:
        db.execute(f"create table weights as from '{folder}/work/weights.parquet'")
    db.execute("""
        create table valid as select distinct code_id,code,who,mode,places from codes join rules using(sys,bill)""")


def network_files(folder):
    exact = (folder / "network_real.parquet").exists()
    return (
        folder / ("network_real.parquet" if exact else "network.parquet"),
        folder / ("ns_net.parquet" if exact else "ns.parquet"),
    )


def network_map(db, folder):
    networks, sets = network_files(folder)
    db.execute(f"""create table networks as select row_number() over(order by network_id)::integer-1 net, *
                    from '{networks}';
                 create table ns as select distinct ns_id from '{folder}/ns.parquet';
                 create table ns_index as select ns_id,row_number() over(order by ns_id)::integer sid from ns""")
    return sets


def extract(db, part, dest):
    penalty = 0 if part.parent.name == "uhc" else 10
    large = part.parent.name == "aetna"
    sets = "wa_sets" if large else "weights"
    db.execute(f"""create or replace temp table eligible as
        select distinct ps_id, ns_id, code, who, mode, basis, rate_e4,
        priority+if(cls='institutional',{penalty},0) target
        from '{part}' semi join {sets} using(ps_id) join valid using(code_id)
        join terms using(pt_id) join choices using(mods,pos,mode,places)""")
    if large:
        # Join only provider sets and specialties that survived this shard.
        db.execute(f"""create or replace temp table needed_roles as
            select distinct ps_id,who from eligible;
            create or replace temp table refs as
            select ps_id,pli_id,who from '{part.parent}/ps_pli.parquet' join needed_roles using(ps_id);
            create or replace temp table weights(ps_id blob,who varchar,pid integer,w utinyint)""")
        for i in range(32):
            db.execute(f"""insert into weights select ps_id,who,pid,least(50,count(distinct npi))
                from (from refs where hash(ps_id)%32={i}) join qualified using(pli_id,who)
                group by all""")
    db.execute(f"""
        copy (select code, pid, basis, who, mode, sid, target, rate_e4, sum(w)::integer w
          from eligible join ns_index using(ns_id) join weights using(ps_id,who)
          group by all order by code,pid,basis,who,mode,sid,target,rate_e4)
          to '{dest}.tmp' (format parquet,compression zstd)""")
    Path(str(dest) + ".tmp").rename(dest)


def memberships(db, folder):
    # Actual file networks only. Construct bitsets without crossing millions of
    # prices with thousands of employer networks sharing the same disclosure.
    path = folder / "work/sets.parquet"
    if not path.exists():
        sets = network_files(folder)[1]
        high = db.execute("select max(net) from networks").fetchone()[0]
        db.execute(f"""create temp table needed as
            select distinct sid from '{folder}/work/match-*.parquet';
            copy (select sid,bitstring_agg(net,0,{high})::varchar bits
              from '{sets}' join networks using(network_id)
              join (from ns_index semi join needed using(sid)) using(ns_id) group by sid)
            to '{path}.tmp' (format parquet, compression zstd)""")
        Path(str(path) + ".tmp").rename(path)
    return {sid: int(bits[::-1], 2) for sid, bits in stream(db, f"from '{path}'")}


def stream(db, sql):
    cur = db.execute(sql)
    while batch := cur.fetchmany(8192):
        yield from batch


def middle(values):
    total = sum(values.values())
    lo, hi = (total + 1) // 2, total // 2 + 1
    first = None
    for amount, weight in sorted(values.items()):
        lo -= weight
        hi -= weight
        if first is None and lo <= 0:
            first = amount
        if hi <= 0:
            return first + amount
    raise ValueError("No weighted median")


def sparse_prices(rows, masks):
    # Thousands of disjoint employer files can contribute to one clinic.
    # Index those terms by network instead of comparing every pair of masks.
    groups = {}
    for sid, rank, value, w in rows:
        bits = masks[sid]
        while bits:
            bit = bits & -bits
            bits ^= bit
            key = bit.bit_length() - 1
            if key not in groups or groups[key][0] > rank:
                groups[key] = (rank, {value: w})
            elif groups[key][0] == rank:
                amounts = groups[key][1]
                amounts[value] = amounts.get(value, 0) + w
    result = defaultdict(int)
    for key, (_, amounts) in groups.items():
        cents = round(round(middle(amounts) / 20000, 2) * 100)
        result[cents] |= 1 << key
    return result


def prices(rows, masks):
    rows = list(rows)
    if len(rows) > 60 and sum(masks[r[0]].bit_count() for r in rows) < 64 * len(rows):
        return sparse_prices(rows, masks)
    # Split intersecting network sets only where the available terms differ.
    # Within each network use best modifier/class rank then NPI-weighted median.
    groups = {}
    for sid, rank, value, weight in rows:
        remaining = masks[sid]
        for mask, (best, amounts) in list(groups.items()):
            common = mask & remaining
            if not common:
                continue
            remaining ^= common
            if rank > best:
                continue
            if common != mask:
                del groups[mask]
                groups[mask ^ common] = (best, amounts)
                amounts = amounts.copy()
            if rank < best:
                amounts = {}
            amounts[value] = amounts.get(value, 0) + weight
            groups[common] = (rank, amounts)
        if remaining:
            groups[remaining] = (rank, {value: weight})
    result = defaultdict(int)
    for mask, (_, amounts) in groups.items():
        cents = round(round(middle(amounts) / 20000, 2) * 100)
        result[cents] |= mask
    return result


def reduce_part(db, file, masks, directory, dest):
    query = f"from '{file}' order by code,pid,basis,who,mode,sid,target,rate_e4"
    with dest.with_suffix(".tmp").open("w", newline="") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        for code, cells in groupby(stream(db, query), lambda r: r[0]):
            pools = defaultdict(lambda: defaultdict(int))
            estimates = []
            for key, group in groupby(cells, lambda r: r[1:5]):
                pid, basis, who, mode = key
                county, label, size = directory[pid]
                pool = (county == "King", basis, who, mode)
                for cents, mask in prices((r[5:] for r in group), masks).items():
                    pools[pool][cents] += mask.bit_count()
                    estimates.append((pool, county, label, size, pid, cents, mask))
            medians = {k: middle(v) for k, v in pools.items()}
            seen = defaultdict(int)
            for pool, county, label, size, pid, cents, mask in sorted(
                estimates, reverse=True
            ):
                if not medians[pool] <= 10 * cents <= 15 * medians[pool]:
                    continue
                key = (pool, county, label)
                mask &= ~seen[key]
                if not mask:
                    continue
                seen[key] |= mask
                _, basis, who, mode = pool
                writer.writerow(
                    (code, pid, basis, who, mode or "-", cents, format(mask, "x"))
                )
    dest.with_suffix(".tmp").rename(dest)


def obj(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    payload = gzip.compress(
        json.dumps(data, separators=(",", ":")).encode(), compresslevel=9, mtime=0
    )
    path.write_bytes(payload)
    if json.loads(gzip.decompress(path.read_bytes())) != data:
        raise ValueError(path)


def export(db, folder):
    payer = folder.name
    hf = HF / payer
    web = WEB / payer
    hf.mkdir(parents=True, exist_ok=True)
    work = folder / "work"
    db.execute(f"""create table priced as select * from read_csv('{work}/final-*.tsv',
        delim='\t', header=false, columns={{'code':'VARCHAR','pid':'INTEGER','basis':'VARCHAR',
        'role':'VARCHAR','modifier':'VARCHAR','cents':'BIGINT','mask':'VARCHAR'}});
        create table routes as select row_number() over(order by mask)::integer as route, mask
            from (select distinct mask from priced);
        copy (select pid provider_id,county,label provider,city,locations offices
          from '{work}/directory.parquet' semi join priced using(pid) order by pid)
          to '{hf}/providers.parquet' {OPTIONS};
        copy (select code,route,county,pid provider_id,basis,role,modifier,cents from priced
          join routes using(mask) join '{work}/directory.parquet' using(pid)
          order by code,route,county,pid,basis,role,modifier)
          to '{hf}/prices.parquet' {OPTIONS};
        copy (from routes order by route) to '{hf}/routes.parquet' {OPTIONS}""")
    emit(
        db,
        folder,
        hf,
        web,
        sum(f[2] for f in sources(payer)),
        (folder / "network_real.parquet").exists(),
    )


def emit(db, folder, hf, web, source_bytes, products):
    payer = folder.name
    routes = {
        r: int(m, 16) for r, m in db.execute(f"from '{hf}/routes.parquet'").fetchall()
    }
    used = 0
    for mask in routes.values():
        used |= mask
    active = [n for n in range(used.bit_length()) if used & (1 << n)]
    label = "product" if products else "file_names[1]"
    db.execute(
        f"""copy (select net,hex(network_id) source_id, {label} as label, file_names[1] as source_file
        from networks where net in (select unnest(?::integer[])) order by net)
        to '{hf}/networks.parquet' {OPTIONS}""",
        [active],
    )
    nets = db.execute(f"from '{hf}/networks.parquet' order by net").fetchall()
    if len(nets) != len(active):
        raise ValueError("Missing network")
    providers = {
        str(r[0]): list(r[1:])
        for r in db.execute(
            f"from '{hf}/providers.parquet' order by provider_id"
        ).fetchall()
    }
    obj(web / "providers.json.gz", providers)
    obj(web / "networks.json.gz", [list(r) for r in nets])
    codes = []
    physical = logical = 0
    query = f"""select code,route,provider_id,basis,role,modifier,cents
                from '{hf}/prices.parquet' order by code,route,provider_id,basis,role,modifier"""
    for code, group in groupby(stream(db, query), lambda r: r[0]):
        if not BILLING.fullmatch(code) or code.startswith("D"):
            raise ValueError(code)
        codes.append(code)
        rows = []
        local = {}
        for _, route, pid, basis, role, mode, cents in group:
            if str(pid) not in providers or cents < 20 or not routes[route]:
                raise ValueError((route, pid, cents))
            if route not in local:
                local[route] = len(local)
            rows.append([local[route], pid, basis, role, mode, cents])
            physical += 1
            logical += routes[route].bit_count()
        obj(web / f"{code}.json.gz", [[format(routes[k], "x") for k in local], rows])
    obj(web / "codes.json.gz", codes)
    counts = db.execute(
        f"select count(*),count(distinct county) from '{hf}/prices.parquet'"
    ).fetchone()
    if not physical or counts[0] != physical:
        raise ValueError("Missing prices")
    report = {
        "networks": len(nets),
        "providers": len(providers),
        "codes": len(codes),
        "counties": counts[1],
        "physical": physical,
        "logical": logical,
        "source": source_bytes,
    }
    for name, root in [("hf", hf), ("r2", web)]:
        sizes = [file.stat().st_size for file in root.iterdir()]
        report[name] = {
            "bytes": sum(sizes),
            "objects": len(sizes),
            "largest": max(sizes),
        }
    print(payer, report, flush=True)
    (folder / "report.json").write_text(json.dumps(report, indent=2))


def build(payer):
    folder = BASE / payer
    work = folder / "work"
    for path, _, size, digest in sources(payer):
        with path.open("rb") as f:
            if (
                path.stat().st_size != size
                or hashlib.file_digest(f, "sha256").hexdigest() != digest
            ):
                raise ValueError(path)
    if not (work / "directory.parquet").exists():
        roster(payer)
    if payer != "aetna" and not (work / "weights.parquet").exists():
        with connect() as db:
            prepare_weights(db, folder)
    with connect() as db:
        mapping(db, folder)
        network_map(db, folder)
        for part in sorted(folder.glob("part-*.parquet")):
            dest = work / ("match-" + part.name)
            if not dest.exists():
                check()
                extract(db, part, dest)
                print("matched", payer, part.name, dest.stat().st_size, flush=True)
    with connect() as db:
        network_map(db, folder)
        masks = memberships(db, folder)
        directory = {
            pid: (county, label, size)
            for pid, county, label, size in db.execute(
                f"select pid,county,lower(label),size from '{work}/directory.parquet'"
            ).fetchall()
        }
        for file in sorted(work.glob("match-*.parquet")):
            dest = work / file.name.replace("match-", "final-").replace(
                ".parquet", ".tsv"
            )
            if not dest.exists():
                check()
                reduce_part(db, file, masks, directory, dest)
                print("processed", payer, file.name, dest.stat().st_size, flush=True)
        export(db, folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("payer", choices=REVS)
    build(parser.parse_args().payer)

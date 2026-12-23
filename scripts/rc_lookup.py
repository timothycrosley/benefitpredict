"""Bounded, local joins against compact network prices. Only the selected slice leaves the server."""

import gzip
import json
import re
from functools import lru_cache, reduce
from operator import or_
from threading import Semaphore

import duckdb

from scripts.rc_sources import BASE, REVS
from scripts.rc_us import STATES

ROOT = BASE.parent / "national-workplace/compact"
SLOT = Semaphore(2)


def connection():
    return duckdb.connect(
        config={
            "threads": 4,
            "memory_limit": "6GB",
            "max_temp_directory_size": "0B",
            "preserve_insertion_order": False,
        }
    )


def label(k, product, issuer, filename):
    if k == "cigna":
        slug = filename.removesuffix("_in-network-rates.json.gz").split("_", 2)[-1]
        return slug.replace("-", " ").upper()
    if k == "bcbs" and product.lower() == "bcbs":
        return issuer + " · " + filename.split("_")[1]
    return product


@lru_cache(maxsize=4)
def catalog(k):
    if k not in ("cigna", "aetna", "uhc", "bcbs"):
        raise ValueError(k)
    out = ROOT / k
    if json.loads((out / "report.json").read_bytes())["sha"] != REVS[k]:
        raise ValueError(k)
    with connection() as db:
        nets = db.execute(f"""select net,product,issuer,source_file,source_id,updated from '{out}/networks.parquet'
         order by net""").fetchall()
    products = {}
    for net, product, issuer, name, sid, date in nets:
        key = label(k, product or k, issuer or k, name)
        products.setdefault(key, []).append([net, name, sid, date, issuer])
    return json.loads((out / "codes.json").read_bytes()), dict(sorted(products.items()))


def query(k, state, code, index):
    codes, products = catalog(k)
    if state not in STATES or code not in codes or not 0 <= index < len(products):
        raise ValueError(code)
    sources = list(products.values())[index]
    out = ROOT / k
    paths = [
        str(out / p) for p in codes[code] if re.fullmatch(r"part-[0-9-]+[.]parquet", p)
    ]
    with connection() as db:
        db.execute(
            """create table selected as select unnest(?::integer[]) net""",
            [[s[0] for s in sources]],
        )
        db.execute(
            """create table amounts as select distinct sid,nid,fmt,cents,roles
              from read_parquet(?) where code=?""",
            [paths, code],
        )
        allowed = sum(1 << (s[0] - 1) for s in sources)
        if k == "aetna":
            masks = {
                nid: int.from_bytes(mask, "big") & allowed
                for nid, mask in db.execute(
                    f"select nid,mask from '{out}/members.parquet' semi join amounts using(nid)"
                ).fetchall()
            }
            db.execute(
                "create table eligible as select unnest(?::integer[]) nid",
                [[nid for nid, m in masks.items() if m]],
            )
        else:
            db.execute(f"""create table eligible as select distinct nid,net from '{out}/members.parquet'
                semi join selected using(net) semi join amounts using(nid)""")
            masks = {}
            for nid, net in db.execute("from eligible").fetchall():
                masks[nid] = masks.get(nid, 0) | (1 << (net - 1))
        db.execute("create table rates as from amounts semi join eligible using(nid)")
        if not db.execute("select count(*) from rates").fetchone()[0]:
            return []
        db.execute(f"""create table matched as select sid,unnest(lids) lid from '{out}/sets-*.parquet' semi join rates using(sid);
           create table relevant as select lid,pg from '{out}/lists.parquet' semi join matched using(lid);
           create table offices as select row_number() over()::int pid,provider,city,postal,roles,pgs
             from '{out}/providers-{state}.parquet' where (roles & (select bit_or(roles) from rates))!=0;
           create table located as select distinct pid,lid from (select pid,unnest(pgs) pg from offices)
              join relevant using(pg);
           create table schedules as select row_number() over()::int rid,* from
             (select lid,fmt,cents,roles,list(nid) nids from rates join matched using(sid)
                semi join located using(lid) group by all);
           create table prices as select provider,city,postal,fmt,cents,list(rid) ids
             from schedules r join located using(lid) join offices p using(pid)
             where (r.roles & p.roles)!=0 group by all""")
        formats = db.execute(f"""select fmt,basis,cls,setting,mods,pos from '{out}/formats.parquet'
           semi join prices using(fmt)""").fetchall()

        # Fold exact file memberships before expanding a schedule to every office.
        def groups(sql):
            cursor = db.execute(sql)
            while batch := cursor.fetchmany(1024):
                yield from batch

        schedules = {
            rid: reduce(or_, map(masks.__getitem__, nids))
            for rid, nids in groups("select rid,nids from schedules")
        }
        rows = []
        links = {}
        active = 0
        for name, city, postal, fmt, cents, ids in groups(
            "from prices order by cents,provider,city,postal,fmt"
        ):
            mask = reduce(or_, map(schedules.__getitem__, ids))
            active |= mask
            rows.append(
                [name, city, postal, fmt, cents, [links.setdefault(mask, len(links))]]
            )
        if not rows:
            return []
        return [
            [s for s in sources if active & (1 << (s[0] - 1))],
            {n: format(v, "x") for v, n in links.items()},
            formats,
            rows,
        ]


def payload(k, state=None, code=None, index=None):
    with SLOT:
        if state is None:
            codes, nets = catalog(k)
            data = [list(codes), list(nets)]
        else:
            data = query(k, state, code, index)
        return gzip.compress(
            json.dumps(data, separators=(",", ":")).encode(), compresslevel=5, mtime=0
        )

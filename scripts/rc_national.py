"""Local network-first RateCommons national serving packs. No publication."""

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts import wa_lookup as wa
from scripts.rc_providers import check, connect
from scripts.rc_sources import BASE, REVS, fetch
from scripts.rc_us import REG, STATES
from scripts.wa_scan import BILLING

ROOT = BASE.parent / "national-workplace"
PAYERS = ("cigna", "bcbs", "aetna", "uhc")


def inputs(payer):
    doc = json.loads((BASE / payer / "manifest.json").read_text())
    if doc["sha"] != REVS[payer]:
        raise ValueError(payer)
    for e in doc["siblings"]:
        key = e["rfilename"]
        if (
            not key.startswith("serving/")
            or not key.endswith(".parquet")
            or key.endswith("pg_network.parquet")
        ):
            continue
        name = Path(key).name
        if "state=" in key:
            state = key.split("state=")[1].split("/")[0]
            if state not in STATES:
                continue
            name = key.split("/")[1] + "-" + state + ".parquet"
        yield ROOT / payer / name, key, e["size"], e["lfs"]["sha256"]


def download():
    check()
    jobs = []
    for payer in PAYERS:
        path = ROOT / payer
        if path.resolve() != path:
            raise ValueError(path)
        path.mkdir(exist_ok=True, parents=True)
        jobs.extend(sorted(inputs(payer), key=lambda x: x[2]))
    if shutil.disk_usage(ROOT).free < 700_000_000_000 + sum(x[2] for x in jobs):
        raise ValueError("reserve")
    print(len(jobs), sum(x[2] for x in jobs), flush=True)

    def get(x):
        try:
            fetch(x)
        except subprocess.CalledProcessError:
            print("failed", x[0], flush=True)
            return x[0]

    with ThreadPoolExecutor(8) as pool:
        failed = list(filter(None, pool.map(get, jobs)))
    if failed:
        for item in jobs:
            if item[0] in failed:
                fetch(item)


BROAD = Path("/mnt/benefitpredict/compact/broad-20261223")
MARKET = Path("/mnt/benefitpredict/staging/broad-20261223/public")
OPT = "(format parquet, compression zstd, compression_level 7, row_group_size 65536)"
OUT = ROOT / "candidate"
ROLES, _, RULES = json.loads((BROAD / "rules.json").read_bytes())
TAX = wa.web.WHO | wa.EXTRA


def marketplace(db):
    codes = set()
    for state in STATES:
        if state == "WA":
            codes.update(
                r[0]
                for r in db.execute(
                    f"select distinct code from '{BROAD}/published-WA/prices.parquet'"
                ).fetchall()
            )
        else:
            codes.update(
                json.loads((MARKET / state / "index.json").read_bytes())["codes"]
            )
    if len(codes) != 20742:
        raise ValueError("Marketplace baseline changed")
    return codes


def definitions(code):
    if not BILLING.fullmatch(code) or code.startswith("D"):
        return []
    if code in RULES:
        return RULES[code]
    if code in ("99281", "99282", "99283", "99284", "99285"):
        return [(ROLES.index("er"), "", ["23"])]
    typ = (
        "MS-DRG"
        if code.startswith("MS-DRG-")
        else "HCPCS"
        if code[0].isalpha()
        else "CPT"
    )
    return [
        (ROLES.index(who), mode, places)
        for who, mode, places in wa.rules(typ, code.removeprefix("MS-DRG-"))
    ]


def roster(k):
    check()
    d = ROOT / k
    out = OUT / k
    out.mkdir(exist_ok=True, parents=True)
    with connect() as db:
        expr = "+".join(
            f"if(regexp_matches(tax,'(^| )({'|'.join(TAX[who])})'),{1 << i}::bigint,0)"
            for i, who in enumerate(ROLES)
        )
        db.execute(f"""create table types as select tax,{expr} as roles from (select distinct tax from '{REG}' where tax is not null);
          create table directory as select npi::bigint npi,state,county,upper(trim(city)) city,postal,organization,roles
          from '{REG}' join types using(tax) where state in {tuple(STATES)} and county is not null and roles>0
          and length(trim(city))>0 and regexp_full_match(postal,'[0-9]{{5}}');
          create table groups as select pg_id,row_number() over(order by pg_id)::int pg,
            nullif(trim(business_names[1]),'') label from '{d}/provider_group.parquet';
          copy (select pg_id,pg from groups) to '{d}/groups.pq' {OPT}""")
        for state in STATES:
            db.execute(f"""copy (select pg,coalesce(label,nullif(trim(organization),'')) as provider,
                 state,county,city,postal,bit_or(roles) as roles
              from '{d}/pg_npi-{state}.parquet' p join groups using(pg_id)
              join (from directory where state='{state}') r on p.npi=r.npi
              where length(coalesce(label,organization))>1 and regexp_matches(coalesce(label,organization),'[A-Za-z]')
              and upper(coalesce(label,organization)) not in ('UNKNOWN','N/A','NONE','NOT PROVIDED','NULL')
              group by all order by pg,county,city,postal,provider)
              to '{out}/providers-{state}.parquet' {OPT}""")
        db.execute(f"""create table used as select pg,bit_or(roles) roles from '{out}/providers-*.parquet' group by pg;
            create table qualified as select distinct pli_id,pg,roles from '{d}/pli_pg.parquet' join groups using(pg_id) join used using(pg);
            create table lists as select pli_id,row_number() over(order by pli_id)::int lid,roles
             from (select pli_id,bit_or(roles) roles from qualified group by pli_id);
            copy (from lists) to '{d}/lists.pq' {OPT};
            copy (select lid,pg from qualified join lists using(pli_id) order by lid,pg) to '{out}/lists.parquet' {OPT}""")
        print(
            k, "lists", db.execute("select count(*) from lists").fetchone(), flush=True
        )


def sets(k):
    d = ROOT / k
    out = OUT / k
    with connect() as db:
        db.execute(f"create table lists as from read_parquet('{d}/lists.pq')")
        for state in STATES:
            path = d / f"pairs-{state}.pq"
            if not path.exists():
                db.execute(f"""copy (select ps_id,lid from '{d}/ps_pli-{state}.parquet'
                    join lists using(pli_id)) to '{path}.tmp' {OPT}""")
                Path(str(path) + ".tmp").rename(path)
        print(k, "pairs ready", flush=True)
        # Provider sets spanning states are repeated across source shards.
        batches = {"cigna": 1, "aetna": 16, "bcbs": 8, "uhc": 1}[k]
        for i in range(batches):
            db.execute(f"""copy (select distinct ps_id,lid from read_parquet('{d}/pairs-*.pq')
                where hash(ps_id)%{batches}={i} order by ps_id,lid) to '{d}/unique-{i}.pq' {OPT}""")
        db.execute(f"""create table sets as select ps_id,row_number() over(order by ps_id)::integer sid,roles
           from (select ps_id,bit_or(roles) roles from read_parquet('{d}/unique-*.pq') join lists using(lid) group by ps_id);
           copy (from sets) to '{d}/sets.pq' {OPT}""")
        print(k, "sets", db.execute("select count(*) from sets").fetchone(), flush=True)
        for i in range(batches):
            db.execute(f"""copy (select sid,lid from read_parquet('{d}/unique-{i}.pq') join sets using(ps_id)
                order by sid,lid) to '{out}/sets-{i}.parquet' {OPT}""")


def networks(k):
    d = ROOT / k
    out = OUT / k
    exact = k != "cigna"
    n = d / ("network_real.parquet" if exact else "network.parquet")
    ns = d / ("ns_net.parquet" if exact else "ns.parquet")
    headers = BASE / k / "match-release=2026-10-source_file.parquet"
    with connect() as db:
        db.execute(f"""create table nets as select row_number() over(order by network_id)::int net,network_id,
            file_names[1] as filename,{"product" if exact else "file_names[1]"} as product from '{n}';
            create table sets as select ns_id,row_number() over(order by ns_id)::int nid from
            (select distinct ns_id from '{d}/ns.parquet');
            copy (from sets) to '{d}/networks.pq' {OPT};
            copy (select net,hex(network_id) as source_id,nets.filename as source_file,product,
                min(json_extract_string(header,'$.reporting_entity_name')) issuer,
                min(json_extract_string(header,'$.last_updated_on')) updated
              from nets join '{headers}' using(network_id) group by all order by net)
              to '{out}/networks.parquet' {OPT}""")
        if (
            db.execute(f"select count(*) from '{out}/networks.parquet'").fetchone()
            != db.execute("select count(*) from nets").fetchone()
        ):
            raise ValueError(k)
        print(
            k,
            "network sets",
            db.execute("select count(*) from sets").fetchone(),
            flush=True,
        )
        if k == "aetna":
            # Employer networks share large overlapping sets. Store a packed bit per
            # actual source file, with net 1 at the least significant bit.
            width = db.execute("select max(net) from nets").fetchone()[0]
            db.execute(f"""copy (select nid,net, nid%64 as bucket
                from '{ns}' join nets using(network_id) join sets using(ns_id))
                to '{d}/packed' (format parquet,partition_by(bucket),overwrite_or_ignore true)""")
            for i in range(64):
                db.execute(f"""copy (select nid,bitstring_agg({width}-net,0,{width - 1})::blob mask
                    from '{d}/packed/bucket={i}/*.parquet' group by nid)
                    to '{d}/masks-{i}.pq' {OPT}""")
                missing = db.execute(f"""select count(*) from '{d}/packed/bucket={i}/*.parquet'
                    join read_parquet('{d}/masks-{i}.pq') using(nid)
                    where get_bit(mask::bit,(octet_length(mask)*8-net)::int)=0""").fetchone()[
                    0
                ]
                if missing:
                    raise ValueError("Lost network memberships")
                if i % 8 == 0:
                    print("bucket", i, flush=True)
            db.execute(f"""copy (from read_parquet('{d}/masks-*.pq') order by nid)
              to '{out}/members.parquet' {OPT}""")
            if (
                db.execute(
                    f"select sum(bit_count(mask::bit)) from '{out}/members.parquet'"
                ).fetchone()
                != db.execute(f"select count(*) from '{ns}'").fetchone()
            ):
                raise ValueError("Network membership count mismatch")
        else:
            db.execute(f"""copy (select net,nid from '{ns}' join nets using(network_id) join sets using(ns_id)
              order by net,nid) to '{out}/members.parquet' {OPT}""")
        print(
            k,
            db.execute(
                f"select count(*),count(distinct nid) from '{out}/members.parquet'"
            ).fetchone(),
            flush=True,
        )


def prices(k):
    d = ROOT / k
    out = OUT / k
    with connect() as db:
        db.execute("set enable_progress_bar=false")
        codes = db.execute(f"""select distinct upper(billing_code_type),upper(trim(billing_code)) from '{d}/code.parquet'
            where lower(negotiation_arrangement)='ffs' and upper(billing_code_type) in ('CPT','HCPCS','MS-DRG')""").fetchall()
        rules = []
        for system, bill in codes:
            if not bill:
                continue
            code = "MS-DRG-" + bill.zfill(3) if system == "MS-DRG" else bill
            for role, mode, places in definitions(code):
                rules.append((system, bill, code, 1 << role, mode, ",".join(places)))
        db.execute(
            """create table rules as select unnest(?::varchar[]) sys,unnest(?::varchar[]) bill,
            unnest(?::varchar[]) code,unnest(?::bigint[]) rolebit,unnest(?::varchar[]) wanted,unnest(?::varchar[]) places""",
            list(zip(*rules)),
        )
        db.execute(f"""create table codes as select distinct code_id,code,rolebit,wanted,places
          from '{d}/code.parquet' c join rules on upper(c.billing_code_type)=sys and upper(trim(c.billing_code))=bill
          where lower(negotiation_arrangement)='ffs';
          create table sets as from read_parquet('{d}/sets.pq');
          create table networks as from read_parquet('{d}/networks.pq') semi join '{out}/members.parquet' using(nid);
          create table terms as select pt_id,round(rate_e4/100)::bigint cents,lower(negotiated_type) basis,
            lower(billing_class) cls,lower(coalesce(setting,'')) setting,
            upper(coalesce(array_to_string(billing_code_modifier,','),'')) mods,
            coalesce(array_to_string(service_code,','),'') pos
            from '{d}/price_term.parquet' where rate_e4>=2000 and lower(negotiated_type) in ('fee schedule','negotiated','per diem')
            and lower(billing_class) in ('institutional','professional');
          create table formats as select row_number() over(order by basis,cls,setting,mods,pos)::int fmt,*
            from (select distinct basis,cls,setting,mods,pos from terms);
          create table term as select pt_id,cents,fmt from terms join formats using(basis,cls,setting,mods,pos);
          drop table terms;
          copy (from formats order by fmt) to '{out}/formats.parquet' {OPT}""")
        combos = []
        modes = db.execute("select distinct wanted,places from rules").fetchall()
        for fmt, mods, pos in db.execute("select fmt,mods,pos from formats").fetchall():
            for mode, places in modes:
                if wa.web._modifier_rank(mods, mode) is not None and wa.web._pos_ok(
                    pos, tuple(places.split(","))
                ):
                    combos.append((fmt, mode, places))
        db.execute(
            """create table combos as select unnest(?::int[]) fmt,unnest(?::varchar[]) wanted,unnest(?::varchar[]) places""",
            list(zip(*combos)),
        )
        print(k, len(rules), len(combos), "ready", flush=True)
        for part in sorted(d.glob("part-*.parquet")):
            target = d / (part.stem + ".pq")
            if target.exists():
                continue
            db.execute(f"""copy (with eligible as (select code,rolebit,ps_id,ns_id,fmt,cents from '{part}'
                join codes using(code_id) join term using(pt_id) join combos using(fmt,wanted,places))
              select code,sid,nid,fmt,cents,bit_or(rolebit) roles from eligible
                join sets using(ps_id) join networks using(ns_id) where sets.roles & rolebit !=0
                group by code,sid,nid,fmt,cents order by code,sid,nid,fmt,cents)
              to '{target}.tmp' {OPT}""")
            Path(str(target) + ".tmp").rename(target)
            print(k, part.stem, target.stat().st_size, flush=True)


def finalize(k, compact_pack=False):
    out = (ROOT / "compact" if compact_pack else OUT) / k
    with connect() as db:
        baseline = marketplace(db)
        for src, *_ in [] if compact_pack else inputs(k):
            if src.name.startswith("part-"):
                p = src.with_suffix(".pq")
                dest = out / (src.stem + ".parquet")
                if not dest.exists():
                    dest.hardlink_to(p)
                if not dest.samefile(p):
                    raise ValueError(dest)
        files = {}
        rows = 0
        for (
            part,
            code,
            n,
        ) in db.execute(f"""select parse_filename(filename),code,count(*) from
          read_parquet('{out}/part-*.parquet',filename=true) group by all order by code,1""").fetchall():
            files.setdefault(code, []).append(part)
            rows += n
        if not files or any(
            not BILLING.fullmatch(c) or c.startswith("D") for c in files
        ):
            raise ValueError(k)
        cnt = "sum(len(pgs))" if compact_pack else "count(*)"
        counts = db.execute(
            f"""select {cnt},count(distinct state),count(distinct county) from '{out}/providers-*.parquet'"""
        ).fetchone()
        nets = db.execute(f"select count(*) from '{out}/networks.parquet'").fetchone()[
            0
        ]
        report = {
            "sha": REVS[k],
            "codes": len(files),
            "overlap": len(files.keys() & baseline),
            "price_rows": rows,
            "provider_links": counts[0],
            "roster_states": counts[1],
            "roster_counties": counts[2],
            "files": nets,
            "parquet": sum(p.stat().st_size for p in out.glob("*.parquet")),
        }
        (out / "pending.json").write_text(json.dumps(files, separators=(",", ":")))
        (out / "pending.json").replace(out / "codes.json")
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(k, report, flush=True)


def build(k):
    if k not in PAYERS:
        raise ValueError(k)
    check()
    if (ROOT / "compact" / k / "report.json").exists():
        raise ValueError("Use a fresh pilot directory to rebuild a finished snapshot")
    for p, _, size, _ in inputs(k):
        if p.stat().st_size != size:
            raise ValueError(p)
    roster(k)
    sets(k)
    networks(k)
    prices(k)
    finalize(k)


def compact(k):
    """Retain price-bearing sets and group repeated IDs without duplicating providers."""
    check()
    src = OUT / k
    out = ROOT / "compact" / k
    if (out / "report.json").exists():
        raise ValueError("Compact package already exists")
    out.mkdir(exist_ok=True, parents=True)
    for f in src.iterdir():
        if f.name.startswith(("providers-", "sets-", "lists.", "report.", "codes.")):
            continue
        dest = out / f.name
        if not dest.exists():
            dest.hardlink_to(f)
        if not dest.samefile(f):
            raise ValueError(f)
    with connect() as db:
        db.execute("set enable_progress_bar=false")

        def verify(before, after, cols):
            def signature(sql):
                return db.execute(
                    f"select count(*),bit_xor(hash({cols})),sum(hash({cols})) from ({sql})"
                ).fetchone()

            if signature(before) != signature(after):
                raise ValueError(after)

        db.execute(
            f"""create table active as select distinct sid from '{src}/part-*.parquet'"""
        )
        for f in sorted(src.glob("sets-*.parquet")):
            dest = out / f.name
            before = f"from '{f}' semi join active using(sid)"
            db.execute(f"""copy (select sid,list(lid order by lid) lids {before} group by sid order by sid)
                to '{dest}' {OPT}""")
            verify(before, f"select sid,unnest(lids) lid from '{dest}'", "sid,lid")
            print(k, f.name, dest.stat().st_size, flush=True)
        db.execute(f"""create table live as select distinct unnest(lids) lid from '{out}/sets-*.parquet';
             copy (select * from '{src}/lists.parquet' semi join live using(lid) order by lid,pg)
                to '{out}/lists.parquet' {OPT};
             create table groups as select distinct pg from '{out}/lists.parquet'""")
        for state in STATES:
            name = f"providers-{state}.parquet"
            dest = out / name
            before = f"from '{src / name}' semi join groups using(pg)"
            db.execute(f"""copy (select state,county,provider,city,postal,roles,list(pg order by pg) pgs
                {before} group by all order by county,provider,city,postal,roles)
                to '{dest}' {OPT}""")
            verify(
                before,
                f"select *,unnest(pgs) pg from '{dest}'",
                "pg,state,county,provider,city,postal,roles",
            )
            print(k, state, dest.stat().st_size, flush=True)
    scope(k)


def scope(k):
    """Exclude known individual-only, ancillary, undated and historical disclosures."""
    out = ROOT / "compact" / k
    headers = BASE / k / "match-release=2026-10-source_file.parquet"
    with connect() as db:
        db.execute(f"""create table allowed as select n.* from '{out}/networks.parquet' n
           where regexp_matches(updated,'(^2026-|/2026)')
           and not regexp_matches(lower(coalesce(product,'')||' '||source_file),'(^|[^a-z])(ind|marketplace|exchange|medicare|medicaid|vision)([^a-z]|$)|allowed-amount')
           and not regexp_matches(lower(coalesce(issuer,'')||' '||coalesce(product,'')),'dominion dental|unitedhealthcare dental')
           and source_id not in (select hex(network_id) from '{headers}' where network_id is not null
              group by network_id having bool_and(lower(coalesce(json_extract_string(header,'$.plan_market_type'),''))='individual'))""")
        removed = db.execute(
            f"select count(*) from '{out}/networks.parquet' anti join allowed using(net)"
        ).fetchone()[0]
        print(k, "excluded", removed, flush=True)
        if removed:
            if k == "aetna":
                raise ValueError("Repack Aetna masks after changing network scope")

            def replace(name, query):
                db.execute(f"copy ({query}) to '{out}/pending.pq' {OPT}")
                (out / "pending.pq").replace(out / name)

            replace("networks.parquet", "from allowed order by net")
            replace(
                "members.parquet",
                f"from '{out}/members.parquet' semi join allowed using(net) order by net,nid",
            )
            db.execute(
                f"create table valid as select distinct nid from '{out}/members.parquet'"
            )
            for f in sorted(out.glob("part-*.parquet")):
                if db.execute(
                    f"select 1 from '{f}' anti join valid using(nid) limit 1"
                ).fetchone():
                    replace(
                        f.name,
                        f"from '{f}' semi join valid using(nid) order by code,sid,nid,fmt,cents",
                    )
    finalize(k, True)


def coverage(k):
    """Check a common billing code down to actual matched locations in each jurisdiction."""
    out = ROOT / "compact" / k
    codes = json.loads((out / "codes.json").read_bytes())
    report = json.loads((out / "report.json").read_bytes())
    with connect() as db:
        db.execute("set enable_progress_bar=false")
        db.execute(
            """create table rates as select sid,bit_or(roles) roles from read_parquet(?)
             where code='99213' group by sid""",
            [[str(out / name) for name in codes["99213"]]],
        )
        db.execute(f"""create table matched as select lid,bit_or(roles) roles from
          (select unnest(lids) lid,roles from '{out}/sets-*.parquet' join rates using(sid)) group by lid;
          create table valid as select pg,bit_or(roles) roles from '{out}/lists.parquet' join matched using(lid) group by pg""")
        states = {}
        for state in STATES:
            states[state] = db.execute(f"""
             with offices as materialized (select row_number() over() pid,provider,city,postal,roles,pgs from '{out}/providers-{state}.parquet'),
              qualified as (select distinct pid from (select pid,roles,unnest(pgs) pg from offices) p join valid using(pg) where p.roles & valid.roles != 0)
             select count(distinct (provider,city,postal)) from offices semi join qualified using(pid)""").fetchone()[0]
        report["99213"] = states
        report["code_index_bytes"] = (out / "codes.json").stat().st_size
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(k, sum(v > 0 for v in states.values()), sum(states.values()), flush=True)


def summary():
    check()
    with connect() as db:
        market = marketplace(db)
    codes = set()
    result = {}
    disclosed = set()
    for k in PAYERS:
        with connect() as db:
            disclosed.update(
                c[0]
                for c in db.execute(f"""select distinct
               case when upper(billing_code_type)='MS-DRG' then 'MS-DRG-'||lpad(trim(billing_code),3,'0')
               else upper(trim(billing_code)) end from '{ROOT / k}/code.parquet'
               where upper(billing_code_type) in ('CPT','HCPCS','MS-DRG') and lower(negotiation_arrangement)='ffs'""").fetchall()
            )
        folder = ROOT / "compact" / k
        codes.update(json.loads((folder / "codes.json").read_bytes()))
        result[k] = json.loads((folder / "report.json").read_bytes())
    report = {
        "payers": result,
        "marketplace": len(market),
        "codes": len(codes),
        "overlap": len(market & codes),
        "missing": sorted(market - codes),
        "extra": sorted(codes - market),
        "absent": sorted(market - codes - disclosed),
        "filtered": sorted((market - codes) & disclosed),
        "parquet": sum(r["parquet"] for r in result.values()),
        "indexes": sum(r["code_index_bytes"] for r in result.values()),
    }
    (ROOT / "compact" / "summary.json").write_text(json.dumps(report, indent=2))
    print({k: v for k, v in report.items() if isinstance(v, int)})


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("download", "build", "compact", "coverage", "summary")
    )
    parser.add_argument("payer", nargs="*")
    args = parser.parse_args()
    if args.action == "download":
        download()
    elif args.action == "summary":
        summary()
    else:
        for payer in args.payer or PAYERS:
            if payer not in PAYERS:
                parser.error("Unknown payer")
            {"build": build, "compact": compact, "coverage": coverage}[args.action](
                payer
            )

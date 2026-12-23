"""Apply WA practice and service rules to each December file in its own ID scope."""

import shutil
import time

from scripts import wa_lookup as wa
from scripts.rc_december import BLUE, ROOT, check, direct, read
from scripts.rc_providers import BILLING, REGISTRY, connect


def screen(name):
    check()
    source = ROOT / "norm" / name
    meta = read(source / "audit.json")
    work = ROOT / "screen" / name
    work.mkdir(exist_ok=True, parents=True)
    net = "uhc" if name.startswith("2026-12-01_") else "direct"
    folder = work / ("kc_" + net)
    folder.mkdir(exist_ok=True)
    wa.D = work
    shutil.copyfile(REGISTRY, work / "registry.parquet")
    shutil.copyfile(source / "providers.parquet", folder / "providers.parquet")
    if not meta["provider_rows"]:
        return
    with connect() as db:
        if not (work / "who-nutrition.parquet").exists():
            wa.roster(db, [net])
    with connect() as db:
        db.execute(f"""create table roster as select replace(parse_filename(filename,true),'who-','') who,pg,org,npi
            from read_parquet('{work}/who-*.parquet',filename=true);
            create temp table rates as select rate_group_id id,upper(billing_code_type) sys,billing_code bill,
              coalesce(nullif(lower(negotiated_type),''),'unspecified') typ,lower(billing_class) cls,
              negotiated_rate price,coalesce(modifiers,'') mods,coalesce(service_codes,'') pos
              from '{source}/rates.parquet' where negotiated_rate>=0.2 and isfinite(negotiated_rate)
              and lower(negotiated_type) not in {wa.web._DOLLAR_TYPES}
              and upper(billing_code_type) in ('CPT','HCPCS','MS-DRG')""")
        mapping = []
        for sys, bill in db.execute("select distinct sys,bill from rates").fetchall():
            code = "MS-DRG-" + bill.zfill(3) if sys == "MS-DRG" else bill
            if BILLING.fullmatch(code) and not code.startswith("D"):
                for who, mode, places in wa.rules(sys, bill):
                    mapping.append((sys, bill, code, who, mode, ",".join(places)))
        if not mapping:
            return
        combos = []
        for (mods,) in db.execute("select distinct mods from rates").fetchall():
            for mode in sorted({x[-2] for x in mapping}):
                rank = wa.web._modifier_rank(mods, mode)
                if rank is not None:
                    combos.append((mods, mode, rank))
        if not combos:
            return
        db.execute(
            """create table mapping as select unnest(?::varchar[]) sys,unnest(?::varchar[]) bill,
          unnest(?::varchar[]) code,unnest(?::varchar[]) who,unnest(?::varchar[]) as mode,unnest(?::varchar[]) places""",
            list(zip(*mapping)),
        )
        db.execute(
            """create table combos as select unnest(?::varchar[]) mods,unnest(?::varchar[]) as mode,unnest(?::integer[]) priority""",
            list(zip(*combos)),
        )
        db.execute(f"""create table eligible as select distinct id,code,sys,typ,who,mode,price,
            priority+if(cls='institutional',{0 if net == "uhc" else 10},0) as target
            from rates join mapping using(sys,bill) join combos using(mods,mode)
            where regexp_matches(pos,'^[,[:space:]]*$') or regexp_matches(pos,'(^|,)[[:space:]]*CSTM')
            or list_has_any(string_split(regexp_replace(pos,'[[:space:]]','','g'),','),string_split(places,','));
            create table refs as select rate_group_id id, provider_group_id pg from '{source}/rate_providers.parquet'
            semi join eligible on rate_group_id=eligible.id;
            create table weighted(code varchar,sys varchar,typ varchar,who varchar,mode varchar,
                org varchar,target int,price double,w bigint)""")
        # Bounded partitions preserve all references for a given code.
        batches = (
            16
            if meta["rate_provider_rows"] > 50000000
            else (8 if meta["rate_provider_rows"] > 30000000 else 1)
        )
        for i in range(batches):
            db.execute(f"""insert into weighted
              with candidates as (select * from eligible where hash(code)%{batches}={i}),
              matched as (select distinct id,who,pg from refs join (select distinct id,who from candidates) using(id)),
              weights as (select id,who,org,least(count(distinct npi),50) w from matched join roster using(pg,who) group by all)
              select code,sys,typ,who,mode,org,target,price,sum(w) from candidates join weights using(id,who) group by all""")
        db.execute(f"""copy (with ranked as (
           select * from weighted qualify target=min(target) over(partition by code,sys,typ,who,mode,org)),
           sums as (select *,sum(w) over win cum,sum(w) over base total from ranked
            window base as (partition by code,sys,typ,who,mode,org),win as (base order by price rows unbounded preceding))
           select code,sys,typ,who,mode,org,min(price) filter(cum>=(total+1)//2) lo,
             min(price) filter(cum>=total//2+1) hi,'{net}' net from sums group by all)
            to '{work}/local.pq' (format parquet,compression zstd);
           create table markets as select distinct '{net}' net,county from '{work}/clinics.parquet'""")
        wa.screen(db, work)
        db.execute(f"""copy (select k.*,c.locations from keep k join
            (select county,label,city,max(locations) locations from '{work}/clinics.parquet' group by all) c using(county,label,city))
            to '{work}/keep.parquet' (format parquet,compression zstd)""")


def run():
    todo = {url.split("/")[-1] for _, url, *_ in direct()} | set(BLUE)
    while todo:
        for name in sorted(todo):
            dest = ROOT / "screen" / name
            if (dest / "done").exists():
                todo.remove(name)
                continue
            if not (ROOT / "norm" / name / "audit.json").exists():
                continue
            print("screen", name, flush=True)
            screen(name)
            (dest / "done").touch()
            todo.remove(name)
        if todo:
            time.sleep(15)


if __name__ == "__main__":
    run()

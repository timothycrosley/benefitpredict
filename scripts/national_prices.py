"""Compute the December estimator baseline. The full lookup adds broad_roster and broad_release."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from scripts import wa_lookup as wa
from scripts.national_batch import OUT
from scripts.national_registry import REG
from scripts.wa_storage import ROOT, data_directory, reservation

PREVIOUS = ROOT / "compact/national-practices-20261220"
BASE = ROOT / "compact/national-practices-20261220-both"
# This frozen subset reproduces the prices and practice IDs in the original
# release. The extension validates the remaining codes against wa_lookup.rules.
CODES = sorted(c for c in wa.ALLCAT if re.fullmatch("[0-9]{5}|[A-CE-Z][0-9]{4}", c))


def calculate(db, state, source, dest, uhc, *, codes=CODES):
    """No identifiers from another file enter any provider-group or rate join."""
    q = db.execute
    q(
        """create or replace temp table prices as
        select rate_group_id, billing_code as code, lower(trim(negotiated_type)) as basis,
          coalesce(modifiers,'') mods, coalesce(service_codes,'') pos,
          lower(billing_class) cls, negotiated_rate as amount
        from read_parquet(?) where billing_code in (from unnest(?))
          and (upper(billing_code_type) in ('HCPCS','CPT/HCPCS','HCPCS/CPT')
             or (upper(billing_code_type)='CPT' and regexp_full_match(billing_code,'[0-9]{5}')))
          and lower(trim(negotiated_type)) in ('negotiated','fee schedule','derived')
          and isfinite(negotiated_rate) and negotiated_rate>=0.20
          and lower(billing_class) in ('professional','institutional','both')""",
        [str(source / "rates.parquet"), codes],
    )
    settings = []
    for code, mods, pos in q("select distinct code,mods,pos from prices").fetchall():
        for who, mode, places in wa.rules("CPT" if code.isdigit() else "HCPCS", code):
            rank = wa.web._modifier_rank(mods, mode)
            if rank is not None and wa.web._pos_ok(pos, places):
                settings.append((code, mods, pos, who, mode, rank))
    q(
        "create or replace temp table settings(code varchar,mods varchar,pos varchar,role varchar,modifier varchar,priority int)"
    )
    if settings:
        db.executemany("insert into settings values(?,?,?,?,?,?)", settings)
    q(
        """create or replace temp table acceptable as select distinct rate_group_id,code,role,modifier,
        basis,amount,priority+if(cls='institutional',?,0) as score from prices join settings using(code,mods,pos)""",
        [0 if uhc else 10],
    )
    q(
        """create or replace temp table links as select distinct rate_group_id,provider_group_id
         from read_parquet(?) semi join acceptable using(rate_group_id)""",
        [str(source / "rate_providers.parquet")],
    )
    q(
        """create or replace temp table roster as
        with r as (select provider_group_id,county,upper(trim(city)) city,npi,kind,tax,
          coalesce(nullif(trim(business_name),''),nullif(trim(organization),'')) as raw_name,
          regexp_replace(tin,'[^0-9]','','g') as digits
          from read_parquet(?) p join read_parquet(?) reg using(npi)
          semi join links using(provider_group_id)
          where state=? and county is not null)
        select distinct provider_group_id,county,city,npi,kind,tax,raw_name,
          if(length(digits)=9 and len(list_distinct(string_split(digits,'')))>1,
               't'||digits,'n'||upper(raw_name)) org
          from r where raw_name is not null and regexp_matches(raw_name,'[a-zA-Z]')
             and not regexp_matches(lower(raw_name),'vamc|veterans|^unknown$|^not available$|^redacted$')""",
        [str(source / "providers.parquet"), str(REG / "registry.parquet"), state],
    )
    q("""create or replace temp table practices as
         select county,org,mode(raw_name order by raw_name) practice,mode(city order by city) city,
         count(distinct npi) as size, count(distinct npi) filter(kind='1') persons,
         bool_or(kind='2' and regexp_matches(tax,'332B|335E|3336|261QS12')) supplier
         from roster group by all""")
    q("""create or replace temp table qualified(
        provider_group_id bigint,county varchar,org varchar,npi varchar,role varchar)""")
    for (who,) in q("select distinct role from acceptable").fetchall():
        tax = (
            wa.web._taxonomy_sql(who, "tax")
            if who in wa.web.WHO
            else "("
            + " OR ".join(
                f"(' ' || tax) LIKE '% {prefix}%'" for prefix in wa.EXTRA[who]
            )
            + ")"
        )
        q(
            f"""insert into qualified with members as (
              select *, {tax} as hit from roster join practices using(county,org)
            ), eligible as (
              select county,org from members group by county,org
              having (count(distinct npi) filter(hit)>=3 or
                if(? in ('imaging','mammo'),bool_or(hit and kind='2'),
                  count(distinct npi) filter(hit)>=0.2*max(size)))
                and (? not in ('dme','cpap','brace') or bool_or(supplier) or max(persons)<=12)
            )
            select distinct provider_group_id,county,org,npi,? from members
              semi join eligible using(county,org) where hit""",
            [who, who, who],
        )
    # Do not count an NPI twice when multiple roster groups attach to one rate.
    q("""create or replace temp table weights as
        with refs as (select rate_group_id,list(provider_group_id) ids from links group by 1),
        singles as (select provider_group_id,county,org,role,least(50,count(distinct npi)) w
                     from qualified group by all)
        select rate_group_id,county,org,role,w from refs join singles on ids[1]=provider_group_id
          where len(ids)=1
        union all
        select rate_group_id,county,org,role,least(50,count(distinct npi)) w
          from (select rate_group_id,unnest(ids) provider_group_id from refs where len(ids)>1)
          join qualified using(provider_group_id) group by all""")
    q(
        """copy (
       with ranked as (select code,county,org,role,modifier,basis,amount,score,sum(w) as weight
         from acceptable join weights using(rate_group_id,role) group by code,county,org,role,modifier,basis,amount,score
         qualify score=min(score) over(partition by code,county,org,role,modifier,basis)),
       counts as (select *,sum(weight) over (base order by amount rows unbounded preceding) cum,
         sum(weight) over base total from ranked
         window base as (partition by code,county,org,role,modifier,basis)),
       med as (select code,county,org,role,modifier,basis,
        round((min(amount) filter(cum>=(total+1)//2)+min(amount) filter(cum>=total//2+1))*50)::bigint cents
        from counts group by all)
       select * from med join practices using(county,org) order by code,county,org
       ) to ? (format parquet,compression zstd)""",
        [str(dest)],
    )


def process(state, jobs):
    with reservation(160_000_000_000, packaging=True):
        folder = data_directory(BASE / state)
        with (
            TemporaryDirectory(dir=folder) as tmp,
            duckdb.connect(
                config={
                    "threads": 4,
                    "memory_limit": "12GB",
                    "temp_directory": tmp,
                    "max_temp_directory_size": "100GB",
                }
            ) as db,
        ):
            for digest, uhc in jobs:
                if not re.fullmatch("[0-9a-f]{64}", digest):
                    raise ValueError(digest)
                dest = folder / (digest + ".parquet")
                if dest.exists():
                    continue
                source = OUT / digest
                if not (source / "meta.json").exists():
                    continue
                meta = json.loads((source / "meta.json").read_bytes())
                if not meta["rate_rows"]:
                    raise ValueError(digest)
                previous = PREVIOUS / state / dest.name
                if (
                    previous.is_file()
                    and not db.execute(
                        """select 1 from read_parquet(?) where lower(billing_class)='both'
                       and billing_code in (from unnest(?)) limit 1""",
                        [str(source / "rates.parquet"), CODES],
                    ).fetchone()
                ):
                    dest.hardlink_to(previous)
                    continue
                part = Path(tmp) / dest.name
                calculate(db, state, source, part, uhc)
                print(
                    state,
                    digest,
                    db.execute(
                        "select count(*),count(distinct code),count(distinct county) from read_parquet(?)",
                        [str(part)],
                    ).fetchone(),
                    flush=True,
                )
                part.replace(dest)

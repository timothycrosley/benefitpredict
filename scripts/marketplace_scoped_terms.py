"""Index the complete replay by original contract conditions without display admission."""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_coverage import INDEX
from scripts.marketplace_alternative_coverage import PIN as INDEX_PIN
from scripts.marketplace_alternative_index import (
    CONFIG,
    OUT,
    RAW,
    RAW_PIN,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
)


def extract(d, raw, dest):
    d.execute(
        """create temp table observations as
    with events as (select scope[1] panel, scope[2] code,scope[3] npi,scope[4] org,scope[5] pos,
         item,rate,price,"group" as provider_group_id,"type" code_type,version,arrangement,
         terms,rate_extensions,status
         from read_json(?,format='newline_delimited',columns={
         'scope':'VARCHAR[]','item':'BIGINT','rate':'BIGINT','price':'BIGINT','group':'BIGINT',
         'type':'VARCHAR','version':'VARCHAR','arrangement':'VARCHAR','terms':'JSON','rate_extensions':'VARCHAR[]','status':'VARCHAR'})),
     typed as (select *,
        terms->>'negotiated_type' basis,terms->>'setting' as setting,
        terms->>'billing_class' billing_class,terms->>'expiration_date' expiry,
        case when json_type(terms,'$.service_code')='ARRAY'
          and list_bool_and(list_transform(json_type(terms,'$.service_code[*]'),lambda x:x='VARCHAR'))
          then try_cast(terms->'service_code' as varchar[]) end places,
        terms->'billing_code_modifier' mods,terms->>'negotiated_rate' amount,
        case when regexp_full_match(expiry,'[0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}')
          then try_strptime(expiry,['%m/%d/%Y','%Y-%m-%d'])::date end expiry_day,
        case when regexp_full_match(amount,'[0-9]+([.][0-9]{1,2}0*)?')
             then try_cast(amount as decimal(16,2))*100 end::bigint cents
        from events)
    select *, case
         when status='active' then 'unmodified'
         when coalesce(basis!='negotiated' or arrangement!='ffs' or billing_class!='professional'
                   or code_type not in ('CPT','HCPCS'),false) then 'other reimbursement'
         when setting='inpatient' then 'other setting'
         when expiry_day<date '2027-01-01' then 'prior expiry'
         when len(places)>0 and list_bool_and(list_transform(places,lambda x:coalesce(regexp_full_match(x,'[0-9]{2}') and x!='00',false)))
              and not list_contains(places,pos) then 'other setting'
         when basis='negotiated' and arrangement='ffs' and billing_class='professional'
          and code_type in ('CPT','HCPCS') and cents>0 and expiry_day>=date '2027-01-01'
          and setting in ('outpatient','both') and list_contains(places,pos)
          and list_bool_and(list_transform(places,lambda x:coalesce(regexp_full_match(x,'[0-9]{2}') and x!='00',false)))
          and json_type(mods)='ARRAY' and json_array_length(mods)>0
          and list_bool_and(list_transform(json_type(mods,'$[*]'),lambda x:x='VARCHAR'))
          and list_bool_and(list_transform(try_cast(mods as varchar[]),lambda x:coalesce(regexp_full_match(x,'[A-Z0-9]{2}'),false)))
          and len(rate_extensions)=0 and coalesce(terms->>'additional_information','')=''
          and len(list_filter(json_keys(terms),lambda x:x not in ('billing_class','billing_code_modifier',
           'expiration_date','negotiated_rate','negotiated_type','service_code','setting','additional_information')))=0
          then 'modifier-specific'
          else 'unresolved' end term_scope
    from typed""",
        [str(raw)],
    )
    require(
        not d.execute("""select 1 from observations where status='active'
      and not coalesce(cents>0 and list_contains(places,pos) and basis='negotiated' and arrangement='ffs'
       and billing_class='professional' and code_type in ('CPT','HCPCS') and expiry_day>=date '2027-01-01'
       and setting in ('both','outpatient') and (mods is null or mods='[]' or mods='null')
       and len(rate_extensions)=0 and coalesce(terms->>'additional_information','')='',false) limit 1""").fetchone(),
        "Unmatched active terms",
    )
    d.execute(
        """copy (select * from observations order by panel,code,pos,npi,org,item,rate,price,provider_group_id)
        to ? (format parquet,compression zstd,row_group_size 16384)""",
        [str(dest)],
    )
    return dict(
        d.execute(
            "select term_scope,count(*) from observations group by all order by all"
        ).fetchall()
    )


def assess(d, k, index):
    p = INDEX / (k + ".parquet")
    require(hashfile(p) == index["sha"], "Changed panel")
    d.read_parquet(str(p)).create_view("a", replace=True)
    q = d.execute
    q(
        """create or replace temp table compared as
       with scopes as (
        select code,pos,npi,org,coalesce(list(distinct cents order by cents) filter(term_scope='unmodified'),[]::bigint[]) amounts,
           count(distinct provider_group_id) groups_seen
        from observations where panel=? group by all)
        select a.*,s.groups_seen,s.amounts is not null and s.amounts is not distinct from a.raw_cents matched
        from a left join scopes s using(code,pos,npi,org)""",
        [k],
    )
    require(
        not q("select 1 from compared where not matched limit 1").fetchone(),
        "Alternative amount drift",
    )
    q(
        """create or replace temp table strata as
       with collapsed as (
         select code,pos,npi,org,provider_group_id,setting,expiry_day,code_type,version,list_sort(places) place_list,
           count(distinct cents) n
         from observations where panel=? and term_scope='unmodified' group by all)
       select code,pos,npi,org,max(n) same_terms
       from collapsed
       group by all""",
        [k],
    )
    cur = q(
        """with by_group as (
         select code,pos,npi,org,provider_group_id,count(distinct cents) n
          from observations where panel=? and term_scope='unmodified' group by all),
       multiple as (select code,pos,npi,org,max(n) max_amounts from by_group group by all)
       select case when same_terms>1 then 'same group and conditions'
            when max_amounts>1 then 'same group, other conditions'
            else 'across groups only' end conflict,
          count(distinct (code,pos,npi,org)) scopes,
          count(*) links,count(distinct(plan_id,county,code)) units
        from compared join strata using(code,pos,npi,org) join multiple using(code,pos,npi,org)
        where status='multiple observed amounts' and role_place and review!='expanded or new plan'
        group by all order by all""",
        [k],
    )
    return cur.fetchall()


def build():
    raw = checked(RAW / "summary.json", RAW_PIN)
    idx = checked(INDEX / "report.json", INDEX_PIN)
    with reservation(900_000_000):
        out = Path(tempfile.mkdtemp(prefix="scoped-terms-", dir=data_directory(OUT)))
        print(out, flush=True)
    report = {"raw": RAW_PIN, "index": INDEX_PIN, "sources": {}, "verified_gains": 0}
    for sha, r in sorted(raw.items()):
        path = RAW / (sha + ".jsonl")
        dest = out / (sha + ".parquet")
        with reservation(900_000_000), duckdb.connect(config=CONFIG) as d:
            require(hashfile(path) == r["proof"], "Replay drift")
            counts = extract(d, path, dest)
            require(sum(counts.values()) == sum(r["terms"].values()), "Lost terms")
            panels = {}
            for k in r["panels"]:
                require(
                    idx[k]["source"] == sha and idx[k]["raw"] == r["proof"],
                    "Inconsistent panel",
                )
                panels[k] = assess(d, k, idx[k])
            report["sources"][sha] = {
                "sha": hashfile(dest),
                "witness": r["proof"],
                "counts": counts,
                "panels": panels,
            }
            (out / "progress.json").write_text(json.dumps(report, indent=2))
            print(panels, flush=True)
    with reservation(1_000_000):
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(out, hashfile(out / "report.json"))


if __name__ == "__main__":
    build()

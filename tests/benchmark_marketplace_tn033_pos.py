"""Private, metadata-only Oscar TN033 contract and billing audit.

Retained reconciliations are at full listing grain. Collapse identical clinician
scopes only for testing competing amounts. No identifiers leave the connection.
"""

import json
import signal
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_oscar_residual as prior
from scripts.marketplace_bcbstx_overlap import role_pos
from scripts.marketplace_oscar_overlap import checked, load
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests.benchmark_marketplace_fl066_pos import peak_kib
from tests.benchmark_marketplace_oh020_pos import AUDIT, OUT, PIN, aggregate

BASE = ROOT / "reports/national-discovery/oscar-tn-lxmt85q9"
CONFIG = {
    "threads": 1,
    "memory_limit": "170MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def inputs(d):
    q = d.execute
    parent = json.loads(checked(prior.PARENT / "manifest.json", prior.PIN))
    load(
        d,
        "previous",
        prior.PARENT / "TN/participation.parquet",
        parent["states"]["TN"]["sha256"],
    )
    m, normalized = prior.PINS["TN033"]
    evidence = json.loads(checked(BASE / "TN033-evidence.json", m))
    source = Path(evidence["source"])
    projection = json.loads(checked(source / "evidence.json", normalized))
    audit = json.loads(checked(AUDIT / "summary.json", PIN))["panels"]["TN033"]
    label, _, net, products, digest, *_ = prior.NETWORKS["TN033"]
    require(
        projection["inputs"]["network"] == label
        and evidence["hold"] == []
        and evidence["group"] == "accepted"
        and products == evidence["products"] == ["23552TN002"]
        and net == audit["network"] == evidence["network"]
        and projection["inputs"]["digest"]
        == evidence["sha256"]
        == digest
        == source.name
        == audit["digest"],
        "Unexpected source",
    )
    load(d, "rejected", AUDIT / "TN033-rejected.parquet", audit["blocked_sha256"])
    q(
        "create temp table panel as select plan_id,county,code,count(*) n from previous where network=? and source_sha=? group by all",
        [net, digest],
    )
    q(
        "create temp table held as select plan_id,county,code,count(*) n from rejected group by all"
    )
    require(
        not q(
            "select 1 from held h left join panel p using(plan_id,county,code) where p.n is null or h.n>p.n limit 1"
        ).fetchall(),
        "Unexpected rejected key",
    )
    q(
        """create temp table retained as select plan_id,county,code,p.n-coalesce(h.n,0) n from panel p left join held h using(plan_id,county,code) where p.n>coalesce(h.n,0)"""
    )
    for name in ("panel", "retained", "rejected"):
        require(
            list(
                q(f"""select {"count(*)" if name == "rejected" else "sum(n)"},count(distinct(plan_id,county,code)),count(distinct(plan_id,county))
             from {name}""").fetchone()
            )
            == audit[name],
            "Prior grouping changed",
        )
    q("""create temp table loss as select distinct plan_id,county,code from rejected
        anti join retained using(plan_id,county,code)""")
    require(q("select count(*) from loss").fetchone() == (418,), "Loss scope")
    for name in ("previous", "panel", "rejected", "retained"):
        q("drop table " + name)
    for name in ("providers", "rates", "rate_providers"):
        f = name + ".parquet"
        load(d, name, source / f, projection["hashes"][f])
    load(
        d,
        "supported",
        BASE / "TN033-supported.parquet",
        evidence["files"]["TN033-supported.parquet"],
    )
    load(d, "billing", Path(evidence["identity_path"]), evidence["identity"])
    q("""create temp table links as select distinct s.plan_id,s.county,s.code,s.role,s.npi,substring(b.org,2) ein,
            s.setting,s.service_codes,s.expires,s.provider_group_id,s.rate_group_id,s.cents,
            regexp_replace(upper(b.provider),'[^A-Z0-9]','','g') alias_key,b.city
         from supported s join billing b using(county,provider_id)
         semi join loss using(plan_id,county,code)""")
    q("drop table supported")
    require(
        q("select count(distinct(plan_id,county,code)) from links").fetchone()
        == (418,),
        "Witness gap",
    )
    q("""create temp table targets as select *,row_number() over() idx from (
         select distinct * exclude(plan_id,county) from links)""")
    return {
        "product": products,
        "header": label,
        "projection": normalized,
        "source": digest,
        "prior": audit["panel"],
        "retained": audit["retained"],
        "rejected": audit["rejected"],
        "pins": [prior.PIN, PIN, m],
    }


def peers(d):
    q = d.execute
    q(
        "create temp table rules(code varchar,role varchar,service_codes varchar,scope varchar[])"
    )
    d.executemany(
        "insert into rules values(?,?,?,?)",
        [
            (c, r, p, role_pos(c, r, p))
            for c, r, p in q(
                "select distinct code,role,service_codes from targets"
            ).fetchall()
        ],
    )
    q("""create temp table people as
         select provider_group_id gid,npi,case when tin_type='ein' and regexp_full_match(tin,'[0-9]{2}-?[0-9]{7}')
          then replace(tin,'-','') end ein,regexp_replace(upper(business_name),'[^A-Z0-9]','','g') business
         from providers where npi in (select npi from targets) or replace(tin,'-','') in (select ein from targets)""")
    q("""create temp table associated as
         select distinct t.idx,p.gid,p.ein is not distinct from t.ein same_biller,true person,p.business=t.alias_key and t.alias_key<>'' named
          from targets t join people p using(npi)
         union select distinct t.idx,p.gid,true,false,p.business=t.alias_key and t.alias_key<>''
          from targets t join people p using(ein) where p.npi is distinct from t.npi""")
    q("""create temp table offers as select rp.provider_group_id gid,r.rate_group_id rid,billing_code code,billing_code_type coding,
           setting,service_codes,try_cast(expiration_date as date) expires,
           try_cast(round(100*negotiated_rate) as bigint) amount,
           coalesce(billing_class='professional' and modifiers='' and negotiated_type='negotiated'
             and negotiation_arrangement='ffs' and billing_code_type in ('CPT','HCPCS')
             and setting in ('outpatient','both') and try_cast(expiration_date as date)>=date '2027-01-01'
             and isfinite(negotiated_rate) and negotiated_rate>0
             and abs(round(100*negotiated_rate)-100*negotiated_rate)<1e-6,false) ok
         from rates r join rate_providers rp using(rate_group_id)
         where rp.provider_group_id in (select gid from associated)
           and billing_code in (select code from targets) and coalesce(modifiers,'')=''
           and coalesce(billing_class,'')<>'institutional'
           and coalesce(try_cast(expiration_date as date)>=date '2027-01-01',true)""")
    q("""create temp table matched as select t.idx,t.code,t.role,t.npi,t.ein,t.cents,t.service_codes original,
           p.gid,r.rid,p.named,p.same_biller,p.person,r.coding,r.ok,r.amount,r.service_codes,
           r.setting=t.setting and r.expires=t.expires and r.service_codes=t.service_codes same_terms,
           r.rid=t.rate_group_id and p.gid=t.provider_group_id own_ref,
           r.amount<>t.cents or not r.ok competing
       from targets t join associated p using(idx) join offers r on r.gid=p.gid and r.code=t.code""")
    require(
        q("""select count(distinct idx)=(select count(*) from targets) from matched
            where ok and person and same_biller and own_ref and same_terms and amount=cents""").fetchone()[
            0
        ],
        "Anchor drift",
    )
    q("""create temp table evaluated as with by_place as (
        select t.idx,unnest(case when len(scope)=0 then ['*'] else scope end) pos
        from targets t join rules using(code,role,service_codes))
        select idx,pos,bool_or(person and same_biller and competing) same_pair,
          bool_or(person and same_biller and competing and same_terms and ok) identical_conflict,
          bool_or(not person and same_biller and competing) other_person,
          bool_or(not same_biller) other_bill,bool_or(not same_biller and competing) rival_bill,
          bool_or(not ok) unknown,
          bool_and(coalesce(named,false)) filter(person and same_biller and own_ref) label_ok
        from matched join by_place using(idx)
        where pos='*' or not coalesce(regexp_full_match(service_codes,'[0-9]{2}(,[0-9]{2})*'),false)
            or list_contains(string_split(service_codes,','),pos)
        group by all""")
    q("""create temp table rows_by_key as select l.*,e.*
         from links l join targets t using(code,role,npi,ein,setting,service_codes,expires,provider_group_id,rate_group_id,cents,alias_key,city)
         join evaluated e using(idx)""")


def compare(d):
    q = d.execute
    q("""create temp table alternatives as select distinct idx,code,role,gid,rid,coding,amount,own_ref,
           service_codes='CSTM-00' neutral
         from matched where person and same_biller and same_terms and ok""")
    q("""create temp table rosters as with refs as (
       select rate_group_id rid,list(distinct provider_group_id order by provider_group_id) roster
       from rate_providers where rate_group_id in (select rid from alternatives) group by all)
       select rid,dense_rank() over(order by roster) roster_id from refs""")
    q("""create temp table scopes as with same as (
       select *,count(distinct amount) over(partition by idx,gid)>1 same_group,
              count(distinct amount) over(partition by idx,rid)>1 same_rate,
              count(distinct amount) over(partition by idx,roster_id)>1 same_roster
       from alternatives join rosters using(rid)),
       grouped as (
       select idx,code,role,neutral,bool_or(same_group) same_group,bool_or(same_rate) same_rate,bool_or(same_roster) same_roster,
          count(distinct gid) groups_seen,count(distinct rid) rates_seen,count(distinct coding) codings,
          list(distinct amount order by amount) amounts
       from same group by all)
       select *,100.0*(amounts[-1]-amounts[1])/amounts[1] spread,amounts[-1]-amounts[1] width_cents from grouped""")
    require(
        q("""select count(*)=(select count(*) from targets) and min(len(amounts))>=2
        and max(codings)=1 from scopes""").fetchone()[0],
        "Competing terms drift",
    )
    q("""create temp table joined as select k.*,s.* exclude(idx,role,code)
       from rows_by_key k join scopes s using(idx,role,code)""")
    q("""create temp table breakdown as select plan_id,county,code,
         bool_and(neutral) neutral,bool_and(identical_conflict) all_identical,bool_and(same_group) all_group,
         bool_and(same_rate) all_rate,bool_and(same_roster) all_roster,
         bool_or(label_ok) label_ok,bool_or(other_person) peer,bool_or(other_bill) alternate,
         bool_or(rival_bill) rival_bill,bool_or(unknown) untyped,
         count(distinct amounts) price_sets,min(len(amounts)) least_amounts,max(len(amounts)) most_amounts,
         min(spread) narrowest,max(spread) widest,
         bool_or(pos='11' and role='primary' and code='99213') office
        from joined group by all""")
    require(
        q("select count(*)=418 and bool_and(all_identical) from breakdown").fetchone()[
            0
        ],
        "Loss panel drift",
    )

    return {
        "keys": aggregate(
            d,
            """select neutral,count(*) units,count(distinct(plan_id,county)) listings,
        countif(all_identical) conflict,countif(all_group) same_group,countif(all_rate) same_rate_group,
        countif(all_roster) same_reference_list,countif(label_ok) name_match,countif(peer) other_clinician,
        countif(alternate) other_bill,countif(rival_bill) other_bill_amount,countif(untyped) unknown_terms,
        countif(office) primary_99213,countif(price_sets=1) one_price_set,min(least_amounts) min_prices,max(most_amounts) max_prices,
        round(min(narrowest),2) low_pct,round(median(widest),2) median_widest_pct,round(max(widest),2) high_pct,
        countif(widest<=10) within_10,countif(widest<=25) within_25,countif(narrowest>100) all_over_double
        from breakdown group by all order by 1""",
        ),
        "records": aggregate(
            d,
            """select neutral,count(distinct idx) observations,count(distinct code) codes,
         count(distinct rid) rate_groups,count(distinct(rid,amount)) rate_amounts,
         count(distinct(code,amount)) code_amounts from alternatives group by all order by 1""",
        ),
        "by_role": aggregate(
            d,
            """select neutral,role,code,count(distinct idx) observations,
          count(distinct (plan_id,county)) listings,count(distinct amounts) sets,
          count(distinct(npi,ein)) pairs,count(distinct ein) bills,
          min(len(amounts)) min_prices,max(len(amounts)) max_prices,round(min(spread),2) min_pct,
          round(max(spread),2) max_pct,count(distinct idx) filter(same_group) group_conflicts,
          count(distinct idx) filter(same_roster) reference_conflicts
         from joined group by all order by 1,2,3""",
        ),
        "patterns": aggregate(
            d,
            """select neutral,
          list_transform(amounts,lambda x:round(x/amounts[1],2)) ratios,
          count(distinct(plan_id,county,code)) units,count(distinct code) codes
         from joined group by all order by 3 desc,ratios""",
        ),
        "repeated": aggregate(
            d,
            """select neutral,code,role,amounts cents,count(distinct(npi,ein)) pairs,count(distinct ein) bills
        from joined group by all having count(distinct (npi,ein))>=2 order by 1,2,3,cents""",
        ),
    }


def run():
    def guard(*_):
        if peak_kib() > 298000:
            raise MemoryError("Working set limit")

    signal.signal(signal.SIGALRM, guard)
    signal.setitimer(signal.ITIMER_REAL, 0.1, 0.1)
    with reservation(2_000_000), duckdb.connect(config=CONFIG) as d:
        report = inputs(d)
        peers(d)

        report["population"] = aggregate(
            d,
            """select count(distinct(plan_id,county)) listings,count(distinct plan_id) plans,
          count(distinct county) counties,count(distinct npi) clinicians,count(distinct ein) billing_ids,
          count(distinct(plan_id,county,code)) units from links""",
        )[0]
        report.update(
            compare(d),
            private=True,
            credit=0,
            peak_kib=peak_kib(),
            limits=[
                "Lost plan-county-code keys only. Peer and billing flags overlap, and listing counts for neutral and explicit sets are not additive.",
                "The same clinician and billing identifier have multiple professional, negotiated FFS amounts within the same setting, expiration date, and explicit POS list or CSTM-00. This does not identify a winning contract.",
                "Percent spread is 100 times the difference between maximum and minimum divided by minimum. Ratios rounded to two decimals are pattern indicators only. A neutral place cannot establish an office.",
                "One row in targets represents a distinct supported anchor, collapsing plan and county. No patient estimate, provider identity or location claim.",
            ],
        )
        path = (
            Path(tempfile.mkdtemp(prefix="tn033-pos-", dir=data_directory(OUT)))
            / "summary.json"
        )
        path.write_text(json.dumps(report, indent=2, sort_keys=True))
        print(
            path,
            hashfile(path),
            report["keys"],
            report["records"],
            report["population"],
            peak_kib(),
        )
    signal.setitimer(signal.ITIMER_REAL, 0)


if __name__ == "__main__":
    run()

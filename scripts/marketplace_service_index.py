"""Private sparse index of service evidence, reconciled against every live listing."""

import json
from pathlib import Path

import duckdb

from benefitpredict.dataset import _WA_FIPS
from scripts.marketplace_any_scope import SCORE_SHA
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory


def load(d, name, fields, rows):
    columns = fields.split()
    args = (
        [list(col) for col in zip(*rows, strict=True)]
        if rows
        else [[] for _ in columns]
    )
    query = ",".join(f'unnest(?::varchar[]) "{col}"' for col in columns)
    d.execute(f"create or replace temp table {name} as select {query}", args)


def patterns(d, state, data, lookup):
    """Share exact evidence vectors across plans with identical code coverage."""
    codes = data["serviceCodes"]
    index = {code: i for i, code in enumerate(codes)}
    entries = {}
    for county, plan, categories in d.execute("""select county,l.plan_id,
        list(code || case when direct_negotiated then 'N' when direct_match then 'F'
        when inferred_product then 'P' when inferred_admission then 'A' else 'B' end)
        from evidence join listings l using(plan,county,network) group by county,l.plan_id""").fetchall():
        vector = ["-"] * len(codes)
        for item in categories:
            vector[index[item[:-1]]] = item[-1]
        entries[county, plan] = lookup.setdefault("".join(vector), len(lookup))
    for county, (_, group) in data["counties"][state].items():
        for row in group:
            plan = data["plans"][row[0]][0]
            key = entries.pop((county, plan), None)
            require((key is not None) == (row[1] > 0), "Missing web service pattern")
            row.append(key)
    require(not entries, "Unexpected web service pattern")


def service_gaps(d, state):
    """Compute the screening denominator without claiming clinical applicability."""
    d.execute(
        """insert into gaps
        with population as (
            select area,count(*) listings,sum(coalesce(weight::double,0)) proxy,
                   countif(coalesce(weight::double,0)=0) unweighted
            from listings group by area),
        known as (
            select l.area,e.code,count(*) n,countif(e.direct_match) matched,
                   countif(e.direct_negotiated) negotiated,countif(e.inferred_product) product,
                   countif(e.inferred_admission) admission,sum(coalesce(weight::double,0)) priced_proxy
            from evidence e join listings l using(plan,county,network) group by l.area,e.code)
        select ? as state,area,code,category,listings,unweighted,
               coalesce(n,0),listings-coalesce(n,0),coalesce(matched,0),coalesce(negotiated,0),
               coalesce(product,0),coalesce(admission,0),round(proxy,3),
               round(greatest(0,proxy-coalesce(priced_proxy,0)),3)
        from population cross join basket left join known using(area,code)""",
        [state],
    )


def export_gaps(d, out):
    require(
        not d.execute("""select 1 from gaps where missing<0 or direct_negotiated>direct
        or direct+inferred_product+admissions>priced or missing_proxy>total_proxy limit 1""").fetchall(),
        "Service scope overlap",
    )
    from scripts.marketplace_missing_rules import unhandled

    d.execute(
        "create temp table unsupported as select unnest(?::varchar[]) code",
        [sorted(unhandled())],
    )
    path = out / "service-gaps.csv"
    d.execute(
        """copy (select gaps.*,case when missing=0 then ''
        when unsupported.code is not null then 'missing_role_and_place_rule'
        else 'insufficient_local_evidence' end as gap_reason
        from gaps left join unsupported using(code) order by missing_proxy desc,missing desc,state,area,code)
        to ? (format csv,header)""",
        [str(path)],
    )
    return hashfile(path)


def export_services(db, out, data):
    source = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    meta = source / "report.json"
    require(hashfile(meta) == SCORE_SHA, "Unknown basket source")
    hashes = json.loads(meta.read_bytes())["files"]
    result = {}
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "2GB", "max_temp_directory_size": "0GB"}
    ) as d:
        for name in ("services", "basket"):
            f = source / (name + ".parquet")
            require(hashfile(f) == hashes[f.name], "Frozen evidence drift")
            d.read_parquet(str(f)).create_view(name)
        require(
            d.execute("select count(*),count(distinct code) from basket").fetchall()
            == [(256, 256)],
            "Unexpected basket",
        )
        d.execute(
            "copy (select code,category from basket order by code) to ? (format parquet,compression zstd)",
            [str(out / "basket.parquet")],
        )
        from scripts.marketplace_missing_rules import unhandled

        data["unmappedCodes"] = sorted(unhandled())
        data["serviceCodes"] = [
            r[0] for r in d.execute("select code from basket order by code").fetchall()
        ]
        d.execute("""create table gaps(state varchar,area varchar,code varchar,category varchar,
            listings integer,unweighted integer,priced integer,missing integer,direct integer,
            direct_negotiated integer,inferred_product integer,admissions integer,total_proxy double,missing_proxy double)""")
        lookup = {}
        for (state,) in db.execute(
            "select distinct state from current_basket order by state"
        ):
            rows = db.execute(
                """select county,plan,canonical_plan,network,basis,services,current_services,direct,direct_negotiated,inferred_product,area,weight
                from current_basket where state=?""",
                (state,),
            ).fetchall()
            load(
                d,
                "listings",
                "county plan plan_id network route prior total direct negotiated inferred area weight fips",
                [(*row, _WA_FIPS[row[0]] if state == "WA" else row[0]) for row in rows],
            )
            links = db.execute(
                """select plan,county,network,code,'direct',basis,sha,snapshot,directory_date from verified_unit where state=?
                union all select plan,county,network,code,'product',basis,sha,snapshot,directory_date from product_unit where state=?
                union all select h.plan,h.county,h.network,h.code,'admission',null,h.sha,null,max(f.updated)
                from hospital_unit h join facility f using(state,plan,county,code,sha)
                where h.state=? and h.basket and not h.prior and f.routed and f.route=h.network
                group by h.plan,h.county,h.network,h.code,h.sha""",
                (state,) * 3,
            ).fetchall()
            load(
                d,
                "links",
                "plan county network code scope basis sha snapshot directory_date",
                links,
            )
            d.execute(
                """create or replace temp table evidence as
                with annotations as (
                  select plan,county,network,code,bool_or(scope='direct') direct_match,
                    bool_or(scope='direct' and basis='negotiated') direct_negotiated,
                    bool_or(scope='product') inferred_product,bool_or(scope='admission') inferred_admission,
                    string_agg(distinct sha,',' order by sha) source_digests,
                    min(snapshot) first_seen,max(snapshot) last_seen,max(directory_date) directory_date_reference
                  from links group by all
                ), historical as (
                  select plan,county,network,code,oldest,newest,undated from listings join services using(county,network)
                  where state=? and prior::int>0
                )
                select county,plan,network,code,coalesce(direct_match,false) direct_match,
                  coalesce(direct_negotiated,false) direct_negotiated,coalesce(inferred_product,false) inferred_product,
                  coalesce(inferred_admission,false) inferred_admission,source_digests,
                  least(oldest::varchar,first_seen) oldest_snapshot,greatest(newest::varchar,last_seen) newest_snapshot,
                  directory_date_reference,undated as undated_baseline
                from historical full join annotations using(plan,county,network,code)""",
                [state],
            )
            require(
                not d.execute(
                    "select 1 from listings group by fips,plan_id having count(*)>1 limit 1"
                ).fetchall(),
                "Ambiguous canonical key",
            )
            require(
                not d.execute(
                    """with counts as (select county,network,count(*) n from services where state=? group by all)
                select 1 from listings left join counts using(county,network)
                where prior::int>0 and prior::int is distinct from n limit 1""",
                    [state],
                ).fetchall(),
                "Historical count mismatch",
            )
            validate(d, state)
            service_gaps(d, state)
            patterns(d, state, data, lookup)
            file = data_directory(out / state) / "services.parquet"
            d.execute(
                """copy (select ?::varchar as state,2027 as year,l.fips county,l.plan_id,l.route,e.* exclude(plan,county)
                from evidence e join listings l using(plan,county,network)
                order by l.fips,l.plan_id,code) to ? (format parquet,compression zstd)""",
                [state, str(file)],
            )
            result[state] = hashfile(file)
        gaps = export_gaps(d, out)
    data["servicePatterns"] = list(lookup)
    return {
        "markets": result,
        "gaps": gaps,
        "codes": hashfile(out / "basket.parquet"),
        "baseline": hashes["services.parquet"],
    }


def validate(d, state):
    errors = d.execute("""with observed as (select plan,county,network,count(*) n,count(distinct code) unique_n,
         sum(direct_match) d,sum(direct_negotiated) v,sum(inferred_product) p from evidence group by all)
         select plan,county,total,n from listings full join observed using(plan,county,network)
         where total is null or total::int<>coalesce(n,0) or n<>unique_n or direct::int<>coalesce(d,0)
            or negotiated::int<>coalesce(v,0) or inferred::int<>coalesce(p,0) limit 3""").fetchall()
    require(not errors, f"{state} service counts disagree {errors}")
    require(
        not d.execute("from evidence anti join basket using(code) limit 1").fetchall(),
        "Unknown service",
    )

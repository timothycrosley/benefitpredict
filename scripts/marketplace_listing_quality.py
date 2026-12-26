"""Compare the frozen basket with the current expanded inventory at listing grain."""

import json
from pathlib import Path

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require


def refresh(db):
    path = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    db.execute("drop table if exists listing_quality")
    db.execute(
        """create table listing_quality(state,county,plan,rucc,choices,oldest,newest,undated,primary key(state,county,plan)) without rowid"""
    )
    with duckdb.connect(config={"threads": 2, "max_temp_directory_size": "0GB"}) as d:
        db.executemany(
            "insert into listing_quality values(?,?,?,?,?,?,?,?)",
            d.execute(
                """select state,county,plan_id,rucc,negotiated_choice::integer,oldest::varchar,newest::varchar,undated::integer
          from read_parquet(?) where candidate""",
                [str(path / "measures.parquet")],
            ).fetchall(),
        )
    db.execute(
        """insert into listing_quality select state,county,plan,rucc,choices,null,null,null from official_supply"""
    )
    # Use the same county classification as other plans in this county.
    # Extra MVP areas have no prior prices, choices or enrollment credit.
    db.execute("""insert into listing_quality
        select o.state,o.county,o.plan,min(q.rucc),0,null,null,null
        from offering o join listing_quality q using(state,county)
        where o.plan='56184NY0220002' and o.prior='official supplemental listing'
          and o.network='56184:NYN001:2027' and o.services=0 and o.weight=0
        group by o.state,o.county,o.plan having count(distinct q.rucc)<=1""")
    if db.execute("select 1 from sqlite_master where name='nd_service'").fetchone():
        db.execute("""update listing_quality as q set choices=(select count(*) from nd_service s where s.plan=q.plan and s.county=q.county and billers>=3)
         where q.state='ND' and q.plan like '37160ND241%' and q.choices=0 and exists(select 1 from nd_service s where s.plan=q.plan and s.county=q.county)""")
    if db.execute(
        "select 1 from sqlite_master where name='rate_overlap_hold'"
    ).fetchone():
        db.execute("""update listing_quality set choices=0,oldest=null,newest=null,undated=null
            where (state,plan,county) in (select state,plan_id,county from rate_overlap_hold)""")
    db.execute("drop table if exists current_basket")
    has_batch = bool(
        db.execute(
            "select 1 from sqlite_master where type='table' and name='billing_batch_unit'"
        ).fetchone()
    )
    batch_union = (
        " union select plan,county,code from billing_batch_unit where new_service"
        if has_batch
        else ""
    )
    db.execute(f"""create table current_basket as with additions as (
        select plan,county,count(*) gained from (
          select plan,county,code from product_component where new_service
          union select plan,county,code from hospital_unit where basket and not prior{batch_union})
          group by plan,county
        ), direct as (
          select plan,county,count(distinct code) n,count(distinct case when basis='negotiated' then code end) negotiated_verified
          from verified_unit group by plan,county
        ), inferred as (
          select plan,county,count(distinct code) products from product_unit group by plan,county
        )
        select o.*,coalesce(a.plan,o.plan) canonical_plan,case when rucc<=3 then 'metro' when rucc between 4 and 9 then 'nonmetro' else 'unknown' end area,
          services+coalesce(gained,0) current_services,coalesce(n,0) direct,coalesce(negotiated_verified,0) direct_negotiated,
          coalesce(products,0) inferred_product,q.choices as three_negotiated_floor,q.oldest as base_oldest,q.newest as base_newest,q.undated as base_undated
        from offering o join listing_quality q using(state,plan,county) left join additions using(plan,county)
        left join direct using(plan,county) left join inferred using(plan,county) left join identity_change a on a.original=o.plan and a.state=o.state and a.county=o.county""")
    require(
        db.execute("select count(*) from offering").fetchone()
        == db.execute("select count(*) from current_basket").fetchone()
        and not db.execute(
            "select 1 from current_basket where current_services>denominator or direct_negotiated>direct or inferred_product>current_services limit 1"
        ).fetchone(),
        "Invalid basket overlay",
    )
    db.execute("create unique index listing_lookup on current_basket(plan,county)")
    db.commit()


def summarize(db, denom):
    groups = []
    for predicate in ["1", "area='metro'", "area='nonmetro'", "area='unknown'"]:
        cur = db.execute(
            f"""select count(*) listings,count(distinct canonical_plan) plans,sum(current_services>0) priced,
             sum(current_services>0 and services=0) first_service,sum(current_services-services) additional_units,
             round(100*avg(1.0*current_services/denominator),3) mean_pct,
             round(100*avg(1.0*three_negotiated_floor/denominator),3) three_negotiated_min_pct,
             sum(current_services*5>=denominator*4) target,
             round(100*sum(weight*(current_services*5>=denominator*4)) / ?,3) national_proxy_points,
             sum(direct) direct_services,sum(direct_negotiated) direct_negotiated,sum(inferred_product) product_services
             from current_basket where {predicate}""",
            (denom,),
        )
        row = dict(zip([k[0] for k in cur.description], cur.fetchone()))
        if row["listings"]:
            groups.append(
                dict(area="all" if predicate == "1" else predicate.split("'")[1], **row)
            )
    return groups


def panel_checks(db, score, panels):
    from scripts.marketplace_extensions import validate_files
    from scripts.marketplace_panels import DIRECTORIES, route_for

    db.execute(
        "create table if not exists panel_review(sha primary key,state,scope,score,report,proof)"
    )
    for state in ("MO", "IN"):
        folder = panels / state
        file = folder / "evidence.json"
        proof = json.loads(file.read_bytes())
        route = route_for(state)
        require(
            proof["route"] == route
            and proof["score"] == score.name
            and proof["directories"] == DIRECTORIES[state],
            "Panel drift",
        )
        validate_files(folder, proof["files"])
        db.execute(
            "replace into panel_review values(?,?,?,?,?,?)",
            (
                route["digest"],
                state,
                route["network"],
                str(score),
                str(folder),
                hashfile(file),
            ),
        )


def settings(db, path):
    db.execute(
        "create table if not exists term_review(sha primary key,url,terms,seconds,scope)"
    )
    db.execute("create table if not exists term_plan(sha,plan,primary key(sha,plan))")
    if not path:
        return
    require(
        hashfile(path)
        == "34c14e2bea71093d2269f5feb2354329eacc507650b91f7a11247a5f7a7eb574",
        "UHC setting audit changed",
    )
    data = json.loads(path.read_bytes())
    with db:
        for r in data:
            require(
                r["terms"]
                and all(
                    t["setting"] == "inpatient"
                    and t["billing_class"] == "institutional"
                    for t in r["terms"]
                )
                and db.execute(
                    "select 1 from source join asset using(sha) where sha=? and url=? and bytes=?",
                    (r["sha256"], r["url"], r["bytes"]),
                ).fetchone(),
                "Setting evidence mismatch",
            )
            db.execute(
                "replace into term_review values(?,?,?,?,?)",
                (
                    r["sha256"],
                    r["url"],
                    sum(t["rows"] for t in r["terms"]),
                    r["elapsed_seconds"],
                    "institutional inpatient only",
                ),
            )
            db.executemany(
                "insert or ignore into term_plan values(?,?)",
                [(r["sha256"], plan) for plan in r["routed_candidates"]],
            )
        db.execute("replace into imported values('term_review',?)", (str(path),))

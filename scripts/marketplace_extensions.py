"""Extend the discovery universe while keeping the old comparison cohort frozen."""

import json
from pathlib import Path

from scripts.marketplace_basket import geography
from scripts.marketplace_continuity import EVIDENCE
from scripts.marketplace_minnesota import BOOK_SHA, COST_SHA
from scripts.national_breadth import STAGE
from scripts.national_release import hashfile
from scripts.national_verify import require


def validate_files(folder, files):
    for name, digest in files.items():
        require(
            Path(name).name == name and hashfile(folder / name) == digest,
            "Input drift " + name,
        )


def minnesota(db, d, path, score):
    metadata = json.loads((path / "metadata.json").read_bytes())
    validate_files(path, metadata["files"])
    validate_files(STAGE / "MN", metadata["prior"])
    require(
        metadata["private"]
        and db.execute("select count(*) from offering where state='MN'").fetchone()[0]
        == 0,
        "Market overlap",
    )
    q = d.execute
    for table in ["plans", "benefits", "continuity"]:
        d.read_parquet(str(path / (table + ".parquet"))).create_view("mn_" + table)
    require(
        q(
            """select count(*),count(distinct (county,plan_id)),count(distinct plan_id),count(distinct county),
       countif(state='MN' and year=2027 and not premium_ready and zip_restrictions='unverified' and source_sha=?),
       countif(network is not null and evidence=?) from mn_plans""",
            [BOOK_SHA, EVIDENCE],
        ).fetchall()
        == [(2640, 2640, 193, 87, 2640, 596)],
        "Invalid official rows",
    )
    require(
        q(
            """select count(*),count(distinct b.plan_id) from mn_plans p join mn_benefits b using(plan_id,metal)
       where p.easy_compare and b.source_sha=?""",
            [COST_SHA],
        ).fetchall()
        == [(783, 54)],
        "Benefit overlay mismatch",
    )
    require(
        not q("""from mn_plans p left join mn_continuity c using(county,plan_id)
       where p.network is distinct from c.network or (p.network is not null and p.network_name<>c.network_name)
       limit 1""").fetchall(),
        "Crosswalk mismatch",
    )
    geography(d)
    q(
        """create temp table extended as with places as (
       select p.*,g.population/count(*) over(partition by county) as share,g.selections,g.rucc
       from mn_plans p join geo g using(state,county)
       ), services as (
       select county,network,count(*) n,countif(negotiated>0) neg,countif(scoped) scoped,
       countif(negotiated>=3) choices from read_parquet(?) where state='MN' group by all)
       select p.*,share*selections/sum(share order by county,plan_id) over() weight,coalesce(n,0) as n,
          coalesce(neg,0) as neg,coalesce(scoped,0) as scoped,coalesce(choices,0) as choices
       from places p left join services using(county,network)""",
        [str(score / "services.parquet")],
    )
    require(
        q("""select count(*),countif(weight>0),countif(n>0),countif(neg<>n)
        from extended""").fetchall()
        == [(2640, 2640, 596, 0)],
        "County service drift",
    )
    db.executemany(
        "insert into offering values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        q("""select state,county,plan_id,left(plan_id,5),carrier,network,
        network_name,evidence,'official supplemental listing',n,neg,scoped,weight,256 from extended""").fetchall(),
    )
    db.executemany(
        "insert into catalog values(?,?,?,?,?,?,?)",
        q("""select distinct state,year,plan_id,carrier,network,network_name,evidence
      from extended""").fetchall(),
    )
    db.executemany(
        "insert into official_supply values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        q("""select state,county,plan_id,name,metal,formulary_name,easy_compare,premium_ready,zip_restrictions,
      source_sha,rucc,choices,submission from extended""").fetchall(),
    )
    db.executemany(
        "insert into official_benefit values(?,?)",
        q("select plan_id,to_json(t) from mn_benefits t").fetchall(),
    )
    db.executemany(
        "insert or ignore into source values(?,?)", metadata["source_urls"].items()
    )
    db.executemany(
        "insert or ignore into routes values(?,?,'official network continuity')",
        q("select distinct plan_id,url from mn_continuity").fetchall(),
    )
    db.executemany(
        "insert or ignore into evidence values(?,?,'official network continuity')",
        q("select distinct plan_id,sha from mn_continuity").fetchall(),
    )
    db.executemany(
        "insert into official_resource values(?,?,?,?,?)",
        [
            (r["plan_id"], r["kind"], r["label"], r["url"], r["status"])
            for r in json.loads((path / "sources.json").read_bytes())
        ],
    )
    db.execute("replace into imported values('minnesota',?)", (str(path),))


def confirmed(db, d, path, score):
    meta = json.loads((path / "manifest.json").read_bytes())
    require(
        meta["inputs"][0] == str(score) and meta["private"], "Wrong evidence supplement"
    )
    from scripts.marketplace_listing_quality import panel_checks

    panel_checks(db, score, Path(meta["inputs"][3]))
    files = []
    for state, info in meta["states"].items():
        p = path / state / "participation.parquet"
        require(hashfile(p) == info["sha256"], "Participation drift")
        files.append(str(p))
    d.read_parquet(files).create_view("all_links")
    if "disclosure_level" in d.table("all_links").columns:
        d.execute(
            "create view confirmed as from all_links where disclosure_level='plan'"
        )
        require(
            not d.execute(
                "from all_links where disclosure_level is null or disclosure_level not in ('plan','product') limit 1"
            ).fetchall(),
            "Unknown scope",
        )
        db.executemany(
            "insert into product_component values(?,?,?,?,?,?,?,?,?)",
            d.execute(
                """with prior as (select distinct state,county,network,code,true present from read_parquet(?))
            select state,county,plan_id,network,code,billing_class,basis,count(*),present is null
            from all_links left join prior using(state,county,network,code)
            where disclosure_level='product' and year=2027 group by all""",
                [str(score / "services.parquet")],
            ).fetchall(),
        )
        db.executemany(
            "insert into product_unit values(?,?,?,?,?,?,?,?,?,?)",
            d.execute("""select state,county,plan_id,network,code,basis,source_sha,
           count(*),min(snapshot)::varchar,min(directory_date)::varchar from all_links
           where disclosure_level='product' and year=2027 group by all""").fetchall(),
        )
    else:
        d.execute("create view confirmed as from all_links")
    q = d.execute
    require(
        list(
            q("""select count(distinct plan_id),count(distinct (plan_id,county)),count(distinct (plan_id,county,code)),
          count(distinct (plan_id,county,code)) filter(basis='negotiated') from confirmed""").fetchall()[
                0
            ]
        )
        == meta["totals"],
        "Evidence counts",
    )
    db.executemany(
        "insert into verified_unit values(?,?,?,?,?,?,?,?,?,?,?)",
        q("""select state,county,plan_id,network,code,billing_class,basis,source_sha,count(*),min(snapshot)::varchar,min(directory_date)::varchar
       from confirmed where year=2027 group by all""").fetchall(),
    )
    require(
        not db.execute("""select 1 from verified_unit v left join offering o using(state,county,plan,network)
       where o.plan is null or o.basis is not 'exact' limit 1""").fetchone(),
        "Unknown plan",
    )
    db.execute("replace into imported values('participation',?)", (str(path),))


def designs(db, d, path, score):
    proof = json.loads((path / "audit.json").read_bytes())
    validate_files(path, proof["files"])

    def records(name):
        return json.loads((path / (name + ".json")).read_bytes())

    docs = records("documents")
    filings = records("filings")
    leads = records("county_leads")
    labels = {r["sbc"]: r["name"] for r in docs if r["terms_extracted"]}
    require(
        len(docs) == 110
        and len(labels) == 54
        and len(filings) == 194
        and len(leads) == 846,
        "Illinois totals",
    )
    require(
        all(
            r["name"] == labels[r["base_sbc"]]
            and r["basis"] == "issuer design by exact filed name"
            for r in filings
        ),
        "Ambiguous design",
    )
    require(
        all(
            not r["zip_verified"]
            and r["availability"] == "issuer product and rating area only"
            for r in leads
        ),
        "Availability drift",
    )
    db.executemany(
        "insert into issuer_design values(?,?,?,?)",
        [(r["hios_id"], r["name"], r["base_sbc"], r["area"]) for r in filings],
    )
    db.executemany(
        "insert into issuer_document values(?,?,?,?)",
        [(r["url"], r["sha256"], r["terms_extracted"], json.dumps(r)) for r in docs],
    )
    db.executemany(
        "insert into design_lead values(?,?,?,?)",
        [
            (r["hios_id"], r["county"], r["age21_initial_cents"], r["proof_page"])
            for r in leads
        ],
    )
    db.executemany(
        "insert or ignore into source values(?,?)",
        [(r["url"], r["sha256"]) for r in docs + proof["issuer_sources"]],
    )
    db.executemany(
        "insert or ignore into attempts values('issuer document',?,?,'SBC',?,200,null,null,?,null,null)",
        [(r["sha256"], r["url"], r["retrieved_at"], r["sha256"]) for r in docs],
    )
    db.execute("replace into imported values('illinois_designs',?)", (str(path),))


def kentucky(db, d, path, score):
    meta = json.loads((path / "audit.json").read_bytes())
    validate_files(path, meta["files"])
    data = json.loads((path / "filings.json").read_bytes())
    require(
        len(data) == 84
        and all(
            k == r["hios_id"]
            and k[5:7] == "KY"
            and not r["verified_county_offers"]
            and r["decision"]["serff"] == r["serff"]
            for k, r in data.items()
        ),
        "KY submission mismatch",
    )
    db.executemany(
        "insert into filing_review values('KY',?,?,0,0)",
        [(k, json.dumps(r)) for k, r in data.items()],
    )
    db.executemany(
        "insert or ignore into source values(?,?)",
        [(r["url"], r["sha256"]) for r in meta["sources"].values() if r.get("url")],
    )
    db.execute("replace into imported values('kentucky',?)", (str(path),))


def virginia(db, d, path, score):
    meta = json.loads((path / "metadata.json").read_bytes())
    validate_files(path, meta["files"])
    require(
        meta["private"] and meta["verified_offerings"] == 0, "Virginia review scope"
    )
    for table in ("plans", "candidates", "footprints"):
        d.read_parquet(str(path / (table + ".parquet"))).create_view("va_" + table)
    require(
        d.execute("""select count(*),count(distinct plan_id),countif(state='VA' and year=2027 and premium_ready=false)
      from va_candidates semi join va_plans using(plan_id)""").fetchone()[::2]
        == (4354, 4354),
        "VA availability drift",
    )
    require(
        d.execute("""select count(*),countif(benefits),countif(len(monthly_cents)=51)
      from va_plans where substr(plan_id,6,2)='VA'""").fetchone()
        == (85, 25, 8),
        "VA design drift",
    )
    designs = json.loads((path / "benefits.json").read_bytes())
    records = []
    for plan, detail, has, rates in d.execute(
        "select plan_id,to_json(p),benefits,monthly_cents is not null from va_plans p"
    ).fetchall():
        require(has == (plan in designs), "VA benefit mismatch")
        records.append(
            (
                plan,
                json.dumps(json.loads(detail) | {"design": designs.get(plan)}),
                has,
                rates,
            )
        )
    db.executemany("insert into filing_review values('VA',?,?,?,?)", records)
    db.executemany(
        "insert into area_review values(?,?,?,?)",
        d.execute("""
        select plan_id,county,to_json(zip_limits),geography_evidence from va_candidates""").fetchall(),
    )
    db.executemany(
        "insert or ignore into source values(?,?)",
        [(url, h) for url, h in meta["inputs"].items() if url.startswith("https://")],
    )
    db.execute("replace into imported values('virginia',?)", (str(path),))


def extend(
    db, d, score, mn=None, participation=None, il=None, ky=None, va=None, folders=None
):
    db.execute(
        "create table if not exists filing_review(state,plan primary key,detail,benefits,rate_schedule)"
    )
    db.execute(
        "create table if not exists area_review(plan,county,zip_limits,evidence,primary key(plan,county))"
    )
    db.execute(
        "create table if not exists product_component(state,county,plan,network,code,billing_class,basis,price_links,new_service)"
    )
    db.execute(
        "create table if not exists product_unit(state,county,plan,network,code,basis,sha,price_links,snapshot,directory_date)"
    )
    db.execute(
        "create table if not exists issuer_design(plan primary key,name,base_sbc,area)"
    )
    db.execute(
        "create table if not exists issuer_document(url primary key,sha,terms_extracted,detail)"
    )
    db.execute(
        "create table if not exists design_lead(plan,county,initial_cents,minimum_match_page,primary key(plan,county)) without rowid"
    )
    db.execute(
        "create table if not exists official_supply(state,county,plan,name,metal,formulary,standard_benefits,premium_ready,zip_status,sha,rucc,choices,submission,primary key(state,county,plan)) without rowid"
    )
    db.execute("create table if not exists official_benefit(plan primary key,terms)")
    db.execute(
        "create table if not exists official_resource(plan,kind,label,url,status)"
    )
    db.execute(
        "create table if not exists verified_unit(state,county,plan,network,code,billing_class,basis,sha,price_links,snapshot,directory_date)"
    )
    for table in (
        "filing_review",
        "area_review",
        "product_component",
        "official_supply",
        "product_unit",
        "issuer_design",
        "issuer_document",
        "design_lead",
        "official_benefit",
        "official_resource",
        "verified_unit",
    ):
        db.execute("delete from " + table)
    for key, folder, loader in [
        ("virginia", va, virginia),
        ("kentucky", ky, kentucky),
        ("minnesota", mn, minnesota),
        ("participation", participation, confirmed),
        ("illinois_designs", il, designs),
    ]:
        old = db.execute("select version from imported where name=?", (key,)).fetchone()
        if folder or old:
            loader(db, d, folder or Path(old[0]), score)

    from scripts.marketplace_supply import attempts, markets

    markets(db, d, folders)
    if participation:
        fl = json.loads((participation / "manifest.json").read_bytes()).get(
            "florida_review"
        )
        if fl:
            directory = Path(
                json.loads((Path(fl) / "MBI-evidence.json").read_bytes())["directory"]
            )
            attempts(db, "FL", json.loads((directory / "attempts.json").read_bytes()))


def progress(db, score):
    def rows(sql):
        cur = db.execute(sql)
        return [dict(zip([c[0] for c in cur.description], r)) for r in cur]

    official = rows("""select state,count(*) offerings,count(distinct plan) plans,count(distinct county) counties,
        sum(standard_benefits) benefit_links,sum(premium_ready) premium_ready,count(distinct case when network is not null then plan end) inferred_plans,
        count(network) inferred_offerings,sum(services*5>=denominator*4) hit_target,sum(weight*(services*5>=denominator*4)) proxy_target
        from official_supply join offering using(state,county,plan) group by state""")
    expanded = rows("""select count(distinct state) markets,count(*) offerings,count(distinct plan) plans,
        sum(services*5>=denominator*4) hit_target,round(100*avg(1.0*services/denominator),3) mean_pct,
        round(100*sum(weight*(services*5>=denominator*4)),2) weighted_numerator from offering""")[
        0
    ]
    expanded["national_proxy_pct"] = round(
        expanded.pop("weighted_numerator") / score["national_selections"], 3
    )
    expanded["any_price_plans"] = score["combined_plans"] + sum(
        r["inferred_plans"] for r in official
    )
    expanded["any_price_offerings"] = score["combined_offerings"] + sum(
        r["inferred_offerings"] for r in official
    )
    regional = rows("""select count(*) offerings,count(distinct plan) plans from offering
        where prior='missing route' and basis='inferred product match' and ((state in ('PA','NJ','NV') and network=issuer||':'||state||'N001:2027') or (state='ND' and network='37160:NDN001:2027') or (state='AL' and network='69461:AL:EXGN'))""")[
        0
    ]
    expanded["new_regional_routes"] = regional
    for kind in ("plans", "offerings"):
        expanded["any_price_" + kind] += regional[kind]
    expanded["official_supplements"] = official
    expanded["illustrative_designs_only"] = (
        rows("""select (select count(*) from issuer_design) plans,
      (select count(*) from issuer_document) documents,(select sum(terms_extracted) from issuer_document) benefit_variants,
      count(*) county_leads,count(minimum_match_page) age21_minimum_checks from design_lead""")
    )
    expanded["inferred_product_with_directory"] = (
        rows("""select state,basis,count(distinct plan) plans,count(*) offerings,
      sum(n) services,sum(price_links) price_links from (
         select state,plan,county,basis,count(distinct code) n,sum(price_links) price_links from product_unit group by 1,2,3,4)
      group by state,basis""")
    )
    expanded["filing_review_only"] = (
        rows("""select state,count(*) filings,sum(benefits) benefit_designs,sum(rate_schedule) rate_schedules,
        sum((select count(*) from area_review a where a.plan=f.plan)) area_leads from filing_review f group by state""")
    )
    expanded["product_components"] = (
        rows("""select state,billing_class,basis,count(*) services,sum(new_service) outside_base,
        count(distinct case when new_service then plan||county end) improved from product_component group by 1,2,3""")
    )
    return expanded, rows("""select state,billing_class,basis,count(distinct plan) plans,sum(price_links) price_links,
        count(*) services from (select state,plan,county,code,billing_class,basis,sum(price_links) price_links
          from verified_unit group by 1,2,3,4,5,6) group by 1,2,3 order by 1,2,3""")

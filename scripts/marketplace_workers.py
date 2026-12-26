"""Parallel, bounded evidence checks for the private discovery inventory."""

import hashlib
import json
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from scripts.marketplace_discovery import DEST, category
from scripts.national_batch import OUT
from scripts.wa_storage import ROOT


def prepare_additions(db):
    """Count a newly priced service once across billing classes and sources."""
    available = {
        name
        for (name,) in db.execute("select name from sqlite_master where type='table'")
    }
    parts = []
    for table, predicate in [
        ("hospital_unit", "basket and not prior"),
        ("product_component", "new_service"),
    ]:
        if table in available:
            parts.append(
                f"select state,plan,county,network,code from {table} where {predicate}"
            )
    db.execute("drop table if exists temp.added_service")
    db.execute(
        "create temp table added_service(state,plan,county,network,added,primary key(state,plan,county,network)) without rowid"
    )
    if parts:
        db.execute(
            "insert into added_service select state,plan,county,network,count(distinct code) from ("
            + " union all ".join(parts)
            + ") group by 1,2,3,4"
        )


def rank(db):
    prepare_additions(db)
    db.executescript("""
    create table if not exists job(stage,key,priority real,status,reason,result,seconds real,
        primary key(stage,key)) without rowid;
    create table if not exists runs(stage,key,started,seconds,reason,result);
    update job set status='ready' where status='running';
    update job set priority=0;
    update job set status='ready',reason=null where stage='retrieve'
        and result like '%Large file requires streaming review%';
    drop table if exists gap;
    create table gap as
    select state,plan,count(*) as offerings,sum(services+coalesce(added,0)=0) as empty,
           sum(weight*(denominator-actual)/denominator) as potential,
           sum(actual) as scoped_negotiated_lower_bound
    from (select *,case when basis='exact' then max(0,negotiated+scoped-services) else 0 end as actual
    from offering left join added_service using(state,plan,county,network)) group by state,plan;
    create unique index gap_plan on gap(plan,state);
    -- Small scheduling bonus for empty listings with unknown enrollment.
    -- Never assign those listings weight in coverage or failure metrics.
    drop table if exists opportunity;
    create table opportunity as
    select sha,count(distinct state) states,count(*) plans,sum(offerings) offerings,
           sum((potential+0.001*empty)*confidence*(1.0+1.0*empty/offerings)) as expected,sum(potential) as potential
    from (select plan,sha,max(case basis when 'exact' then 1.0 when 'index ID' then 0.8
        when 'network-name match' then 0.4 else 0.15 end) confidence
        from evidence group by plan,sha) join gap using(plan) group by sha;
    create unique index opp_source on opportunity(sha);
    drop table if exists failure;
    create table failure as
    with ranked as (select *,row_number() over(partition by url order by case when typeof(at)='text' then (julianday(at)-2440587.5)*86400.0 else at end desc,seq desc,origin desc) n
        from attempts where origin!='index' and (reason is not null or sha is not null or status between 200 and 299))
    select url,reason,status,at from ranked where n=1 and reason is not null;
    create index failure_url on failure(url);
    create table if not exists classification(url primary key,category,finding);
    create table if not exists page_review(parent,url,sha,decision,primary key(parent,url,sha)) without rowid;
    drop table if exists impact;
    create table impact as
    select reason,count(*) plans,sum(offerings) offerings,sum(empty) empty,round(sum(potential),1) proxy
    from (select distinct reason,plan from failure join routes using(url)
        where not exists(select 1 from classification c where c.url=failure.url and c.category in ('vision','dental','BCBS historical'))) join gap using(plan) group by reason;
    """)
    with db:
        # Actual measured wall time includes queue contention. Keep a nonzero
        # launch cost and use file length for work we have never performed.
        speed = (
            db.execute("""select sum(a.bytes)/sum(j.seconds) from job j join asset a
            on a.sha=j.key where j.stage='retrieve' and j.status='done' and j.seconds>0""").fetchone()[
                0
            ]
            or 100_000_000
        )
        insert = """insert into job(stage,key,priority,status) values(?,?,?,'ready')
           on conflict(stage,key) do update set priority=excluded.priority"""
        for (
            sha,
            expected,
            size,
            states,
        ) in db.execute("""select sha,expected,bytes,states from opportunity join asset using(sha)
                where expected>0"""):
            if not re.fullmatch("[0-9a-f]{64}", sha):
                continue
            cached = (OUT / sha / "meta.json").is_file()
            # Cost in seconds at conservative local read bandwidth, with a fixed startup penalty.
            score = (
                expected
                * (1 + 0.1 * (states - 1))
                / (1 + (0 if cached else (size or 0) / speed))
            )
            db.execute(insert, ("parse" if cached else "retrieve", sha, score))
        for (
            url,
            weight,
        ) in db.execute("""select url,sum((potential+0.001*empty)*(1.0+1.0*empty/offerings)) from (select distinct plan,url from lead) join gap using(plan)
               group by url having sum(potential+0.001*empty)>0"""):
            db.execute(insert, ("discover", url, weight / 10))
        db.execute("""update job as child set priority=coalesce((select priority from job
           where stage='parse' and key=child.key),0) where child.stage in ('match','verify')""")
        for r in admissions():
            db.execute(insert, ("hospital", r["digest"], 1_000_000))
    print(
        "Prioritized",
        db.execute("select stage,status,count(*) from job group by 1,2").fetchall(),
        flush=True,
    )


def admissions():
    from scripts.marketplace_setting import BIN
    from scripts.national_release import hashfile

    if BIN.is_file():
        folder = ROOT / "normalized/national-coverage/admissions" / hashfile(BIN)
        if (folder / "inventory.json").is_file():
            for r in json.loads((folder / "inventory.json").read_bytes()):
                yield {**r, "folder": folder / r["digest"]}


def hospital(r, roster, folder, recovered=None):
    from scripts.national_registry import REG
    from scripts.national_release import hashfile

    if (
        hashfile(roster)
        != "db9857ea015e9a6839252ddfdd99994565e707c41b617fd85c6496bbb04c19bd"
    ):
        raise ValueError("Hospital roster checksum")
    for name, sha in r["hashes"].items():
        if hashfile(r["folder"] / name) != sha:
            raise ValueError("Admission checksum")
    out = folder / (r["digest"] + ".parquet")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "1GB", "max_temp_directory_size": "0GB"}
    ) as d:
        d.read_parquet(str(REG / "registry.parquet")).create_view("registry")
        if recovered:
            d.execute(
                """create temp table extra as select state,city,postal,npi,county as confirmed_county
              from read_parquet(?) where previous is null and state=?""",
                [str(recovered), r["state"]],
            )
            d.execute("""create view locations_registry as select r.* replace(coalesce(county,confirmed_county) as county)
               from registry r left join extra using(state,city,postal,npi)""")
        else:
            d.execute("create view locations_registry as from registry")
        d.execute(
            """create table hospital as
        with locations as (
        select distinct state,county,city,postal,organization,npi,tin,
        'MS-DRG-'||right(billing_code,3) as code,negotiated_rate,expiration_date
        from read_parquet(?) r join read_parquet(?) l using(rate_group_id)
        join read_parquet(?) p using(provider_group_id)
        join locations_registry n using(npi)
        join read_csv(?,columns={'npi':'VARCHAR'},header=false) using(npi)
        where state=? and kind='2' and county is not null and length(organization)>2
        and length(city)>0 and length(tin)>0 and billing_code_type='MS-DRG'
        and setting='inpatient' and billing_class='institutional' and negotiated_type='negotiated'
        and negotiation_arrangement='ffs' and modifiers='' and service_codes=''
        and try_cast(expiration_date as date)>=date '2026-12-25'
        and negotiated_rate between 1 and 250000),
        stable as (select state,county,tin,code,min(organization) organization,min(city) city,
        min(postal) postal,list(distinct npi order by npi) npis,
        min(expiration_date) expires,round(min(negotiated_rate)*100)::bigint cents
        from locations group by all having count(distinct negotiated_rate)=1
        and count(distinct (organization,city,postal))=1)
        select *,? as sha,? as network,'2026-12-01' as snapshot,'inpatient' as setting,
        'institutional' as billing_class,'negotiated' as basis,'unverified' as participation
        from stable window w as (partition by state,code) qualify cents between median(cents) over w/5 and median(cents) over w*3
        """,
            [
                str(r["folder"] / (name + ".parquet"))
                for name in ("rates", "rate_providers", "providers")
            ]
            + [
                str(roster),
                r["state"],
                r["digest"],
                r["network"],
            ],
        )
        rows, counties, codes = d.execute(
            "select count(*),count(distinct county),count(distinct code) from hospital"
        ).fetchone()
        tmp = out.with_suffix(".part")
        d.execute(
            "copy (from hospital order by code,county,tin) to ? (format parquet, compression zstd)",
            [str(tmp)],
        )
        tmp.replace(out)
        return {
            "state": r["state"],
            "rows": rows,
            "counties": counties,
            "codes": codes,
            "sha256": hashfile(out),
        }


def check(stage, key, data):
    if stage == "hospital":
        return hospital(*data)
    if stage == "discover":
        return {"indexes": data}
    if stage == "retrieve":
        from compression import zstd

        path = Path(data).resolve(strict=True)
        if ROOT not in path.parents or not path.is_file():
            raise ValueError("Missing file on data disk")
        with (
            zstd.open(path, "rb") if path.suffix == ".zst" else path.open("rb")
        ) as stream:
            digest = hashlib.sha256()
            n = 0
            while chunk := stream.read(1024 * 1024):
                n += len(chunk)
                digest.update(chunk)
        if digest.hexdigest() != key:
            raise ValueError("Checksum mismatch")
        return {"bytes": n}
    if stage == "parse":
        meta = json.loads((OUT / key / "meta.json").read_bytes())
        return {
            k: meta[k]
            for k in (
                "rate_rows",
                "provider_rows",
                "rate_provider_rows",
                "last_updated_on",
            )
        }
    if stage == "match":
        return {"plans": data}
    if stage == "verify":
        with duckdb.connect(config={"threads": 1}) as d:
            for name, field in [
                ("rates", "rate_rows"),
                ("providers", "provider_rows"),
                ("rate_providers", "rate_provider_rows"),
            ]:
                count = d.execute(
                    "select count(*) from read_parquet(?)",
                    [str(OUT / key / (name + ".parquet"))],
                ).fetchone()[0]
                if not count or count != data[field]:
                    raise ValueError("Parquet metadata mismatch " + name)
        return dict(counts_agree=True, **data)
    raise ValueError("Unknown stage")


DEFAULT_STAGES = {
    "hospital": 4,
    "discover": 4,
    "retrieve": 6,
    "parse": 6,
    "match": 4,
    "verify": 6,
}


def resolve_stages(workers=None):
    if workers is None:
        return dict(DEFAULT_STAGES)
    if isinstance(workers, dict):
        return {k: max(1, int(v)) for k, v in workers.items()}
    n = min(6, max(1, int(workers)))
    return {stage: n for stage in DEFAULT_STAGES}


def work(db, build, limit, workers=None):
    from scripts.wa_storage import data_directory

    folder = data_directory(DEST / "hospitals")
    files = {r["digest"]: r for r in admissions()}
    stages = resolve_stages(workers)
    futures = {}
    started = time.time()
    finished = 0
    last_report = started
    db.execute(
        "create index if not exists queue_order on job(stage,status,priority desc)"
    )
    db.execute("create index if not exists evidence_key on evidence(sha)")
    db.commit()
    has_outbound = bool(
        db.execute(
            "select 1 from sqlite_master where type='table' and name='outbound'"
        ).fetchone()
    )
    with ThreadPoolExecutor(max_workers=sum(stages.values())) as pool:
        while True:
            for stage, capacity in stages.items():
                slots = min(
                    capacity - sum(t[0] == stage for t in futures.values()),
                    limit - finished - len(futures),
                )
                if slots <= 0:
                    continue
                for key, priority in db.execute(
                    """select key,priority from job where stage=? and status='ready'
                    and priority>0 order by priority desc limit ?""",
                    (stage, slots),
                ).fetchall():
                    if stage == "hospital":
                        data = files[key], build / "rates-us/hospitals.csv", folder
                    elif stage == "discover":
                        host = urlsplit(key).hostname
                        found = {
                            u
                            for (u,) in db.execute("select url from insurer_index")
                            if urlsplit(u).hostname == host
                        }
                        if has_outbound:
                            found.update(
                                u
                                for (u,) in db.execute(
                                    "select distinct url from outbound where parent=?",
                                    (key,),
                                )
                                if re.search(r"\.(?:json|zip|gz)$", u, re.IGNORECASE)
                            )
                        data = sorted(found)
                    elif stage == "retrieve":
                        data = db.execute(
                            "select path from asset where sha=?", (key,)
                        ).fetchone()[0]
                    elif stage == "match":
                        data = db.execute(
                            """select distinct e.plan,e.basis from evidence e join gap using(plan)
                          where sha=? order by 1,2""",
                            (key,),
                        ).fetchall()
                    elif stage == "verify":
                        data = json.loads(
                            db.execute(
                                "select result from job where key=? and stage='parse'",
                                (key,),
                            ).fetchone()[0]
                        )
                    else:
                        data = None
                    db.execute(
                        "update job set status='running' where stage=? and key=?",
                        (stage, key),
                    )
                    futures[pool.submit(check, stage, key, data)] = (
                        stage,
                        key,
                        priority,
                        time.time(),
                    )
            db.commit()
            if not futures:
                break
            for f in wait(futures, timeout=5, return_when=FIRST_COMPLETED).done:
                stage, key, priority, at = futures.pop(f)
                elapsed = time.time() - at
                reason = None
                try:
                    result = f.result()
                    if (
                        stage == "discover"
                        and not result["indexes"]
                        or stage == "match"
                        and not result["plans"]
                        or stage == "hospital"
                        and not result["rows"]
                    ):
                        reason = "insufficient matching evidence"
                except Exception as exc:  # noqa: BLE001 - isolate one failed source
                    result = {"error": str(exc)[:250]}
                    reason = (
                        "missing file"
                        if isinstance(exc, FileNotFoundError)
                        else category(None, str(exc))
                    )
                    if reason == "transport error":
                        reason = "unsupported format"
                payload = json.dumps(result)
                db.execute(
                    "insert into runs values(?,?,?,?,?,?)",
                    (stage, key, at, elapsed, reason, payload),
                )
                db.execute(
                    "update job set status=?,reason=?,result=?,seconds=? where stage=? and key=?",
                    (
                        "held" if reason else "done",
                        reason,
                        payload,
                        elapsed,
                        stage,
                        key,
                    ),
                )
                nxt = {"parse": "match", "match": "verify"}.get(stage)
                if nxt and not reason:
                    db.execute(
                        """insert into job(stage,key,priority,status) values(?,?,?,'ready')
                    on conflict(stage,key) do update set priority=excluded.priority""",
                        (nxt, key, priority),
                    )
                finished += 1
            db.commit()
            if time.time() - last_report >= 30:
                last_report = time.time()
                report(
                    db,
                    {
                        "completed_attempts": finished,
                        "elapsed": round(last_report - started, 2),
                        "running": True,
                    },
                )

                print(
                    finished,
                    "tasks",
                    round(finished / (time.time() - started), 1),
                    "tasks/s",
                    flush=True,
                )
    return {"completed_attempts": finished, "elapsed": round(time.time() - started, 2)}


def backlog(db):
    """Rank the next review for each network. Never promote an inferred link."""
    db.executescript("""
    drop table if exists next_review;
    create table next_review as
    with products as (
      select state,plan,county,count(distinct code) products from product_unit group by state,plan,county
    ), direct as (
      select state,plan,county,count(distinct code) verified from verified_unit group by state,plan,county
    ), directory as (
      select state,plan,county,max(routed and basket) supported
      from facility group by state,plan,county
    ), fees as (
      select state,plan,county,count(distinct code) verified_fees
      from clinician_unit group by state,plan,county
    ), sources as (
      select plan,count(distinct e.sha) retained,count(distinct case when j.status='done' then e.sha end) checked
      from evidence e join asset a using(sha) left join job j on e.sha=j.key and j.stage='verify'
      group by plan
    ), listing as (
      select o.*,exists(select 1 from term_plan t where t.plan=o.plan) reviewed_settings,coalesce(products,0) product_links,coalesce(verified,0) direct_links,coalesce(verified_fees,0) fees,coalesce(added,0) extra,coalesce(supported,0) supported,
             coalesce(retained,0) retained,coalesce(checked,0) checked
      from canonical_offering o left join added_service using(state,plan,county,network)
      left join products using(state,plan,county) left join direct using(state,plan,county)
      left join fees using(state,plan,county) left join directory using(state,plan,county) left join sources using(plan)
    ), activities as (
      select state,issuer,carrier,network,basis,count(distinct plan) plans,count(*) offerings,
        sum(reviewed_settings) inpatient_routes,sum(services+extra=0) empty,sum(supported) corroborated,sum(fees) fee_services,sum(product_links) product_services,sum(direct_links) direct_services,
        max(retained) largest_plan_file_count,max(checked) checked_files_per_plan_max,
        round(sum(weight*(denominator-services-extra)/denominator),2) service_gap,
        sum(services=0 and extra>0) first_services,
        sum(extra) additional_services,
        round(sum(weight*(denominator-case when basis='exact' then
         max(0,negotiated+scoped-services) else 0 end)/denominator),2) verification_gap
      from listing group by state,issuer,carrier,network,basis
    )
    select *,case when network is null then 'Find exact issuer plan and network crosswalk'
       when inpatient_routes>0 then 'Seek a distinct outpatient source. Retained exchange schedules are inpatient only'
       when product_services>0 then 'Locate a direct plan ID disclosure for the directory-supported product'
       when fee_services>0 then 'Find separate negotiated disclosures beyond corroborated professional schedules'
       when corroborated>0 then 'Confirm admission schedule attribution and find separate outpatient disclosures'
       when checked_files_per_plan_max>0 then 'Review retained provider, setting and network exclusions'
       when largest_plan_file_count>0 then 'Review retained disclosure format and payment terms'
       else 'Locate a current medical disclosure' end next_action,
       (0.5*verification_gap + 0.5*service_gap + service_gap*empty/offerings + 0.001*empty) * case when basis='exact' then 1.0 when corroborated>0 then 0.6
         when network is not null then 0.4 else 0.15 end /
         case when fee_services>0 then 10.0 when checked_files_per_plan_max>0 then 1.0 when largest_plan_file_count>0 then 3.0 else 10.0 end priority
    from activities;
    """)
    if db.execute("select 1 from sqlite_master where name='market_conflict'").fetchone():
        db.execute("""update next_review set next_action=(select reason from market_conflict m where m.network=next_review.network)
                  where network in (select network from market_conflict)""")
    for table in ("la_market_hold","variant_market_hold","variant_only_hold"):
        if db.execute("select 1 from sqlite_master where name=?",(table,)).fetchone():
            db.execute(f"""update next_review set next_action='Verify marketplace variant before reusing this shared schedule. See ' || ? || ' for affected plans.'
                where network in (select network from {table} where network is not null)""",(table,))
    from scripts.marketplace_registry import apply_backlog_holds

    apply_backlog_holds(db)
    import csv

    cur = db.execute(
        "select * from next_review order by priority desc,state,issuer,network"
    )
    tmp = DEST / "backlog.tmp"
    with tmp.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([d[0] for d in cur.description])
        writer.writerows(cur)
    tmp.replace(DEST / "backlog.csv")


def report(db, stats):
    def rows(sql):
        cur = db.execute(sql)
        return [dict(zip([d[0] for d in cur.description], r)) for r in cur]

    score_path = Path(
        db.execute("select version from imported where name='score'").fetchone()[0]
    )
    score = json.loads((score_path / "report.json").read_bytes())
    result = dict(
        stats,
        generated_at=time.time(),
        tasks_per_second=round(
            stats["completed_attempts"] / max(0.01, stats["elapsed"]), 1
        ),
        basket=[row for row in score["summary"] if row["area"] == "all"],
        any_price_including_inferred={
            "plans": score["combined_plans"],
            "offerings": score["combined_offerings"],
        },
        unlisted_markets=rows("""select state,count(distinct plan) filings from filing
            where plan not in (select plan from withdrawn) and state not in (select state from offering) group by state order by 2 desc"""),
        inpatient_reviews=rows(
            "select count(*) files,sum(terms) prices,round(sum(seconds),3) seconds from term_review"
        ),
        active_sources=rows("""select count(*) attempted,count(distinct url) endpoints
            from attempts where url!=''"""),
        artifact_checks=rows("""select count(*) digests,sum(a.bytes) stored_bytes
           from job j join asset a on j.key=a.sha where j.stage in ('verify','retrieve') and j.status='done'"""),
        review_backlog=rows("""select finding,coalesce(decision,'unreviewed') previous_repair,
            count(*) sources,sum(a.bytes) stored_bytes from job j join asset a on a.sha=j.key
            join review using(sha) left join repair using(sha)
            where stage='retrieve' group by 1,2 order by 3 desc"""),
        history=rows("""select count(*) tasks,round(max(started+seconds)-min(started),1) span_seconds,
            count(distinct key) keys_investigated,round(count(*)/(max(started+seconds)-min(started)),2) tasks_per_second from runs"""),
        matching_holds=rows("""select stage,reason,count(*) plans,sum(offerings) offerings
            from (select distinct stage,reason,plan from job join evidence on key=sha where status='held'
            union select distinct stage,job.reason,plan from job join lead on key=url where status='held')
            join gap using(plan) group by stage,reason"""),
        public_reviews=rows(
            "select decision,count(distinct url) links from page_review group by decision"
        ),
        remaining_after_admissions=rows("""select sum(empty) without_any_basket_service,
         sum(offerings) offerings from next_review"""),
        next_actions=rows(
            "select * from next_review order by priority desc,state,issuer,network limit 10"
        ),
        publication="private",
        facility_corroboration=rows("""select count(*) offerings,sum(routed) routed,sum(service) routed_basket
            from (select state,county,plan,max(routed) routed,max(routed and basket) service
            from facility group by state,county,plan)"""),
        admissions_pending_biller_review=rows("""select state,reason,count(distinct sha) sources,
            count(distinct plan||'/'||county) listings,sum(basket and not prior) basket_units
            from admission_hold group by state,reason order by state"""),
        admission_supplement=rows("""select count(*) offerings,sum(first_service) first_service,sum(pairs) new_pairs
            from (select state,county,plan,max(basket and not h.prior and o.services=0) first_service,
            sum(basket and not h.prior) pairs from hospital_unit h join offering o using(state,county,plan,network)
            group by state,county,plan)"""),
        participation_measured="directory and published rate matches, separated by disclosure level",
        aws_usd=0,
        aws_experimental_limit_usd=50,
        retrieval_count_by_stage=rows("""select origin,stage,count(*) as attempts,count(distinct url) endpoints
            from attempts where origin='public' group by 1,2"""),
        billing=score.get("billing"),
        clinician_fee_schedules=rows("""select state,count(distinct plan) plans,count(*) offerings,
            sum(n) services,sum(choices) three_practices from (
            select state,plan,county,count(*) n,sum(practices>=3) choices from (
              select state,plan,county,code,max(practices) practices from clinician_unit group by 1,2,3,4)
            group by 1,2,3) group by state"""),
        catalog=rows(
            "select year,count(distinct state) markets,count(distinct plan) plans from catalog group by year"
        ),
        gaps=rows(
            "select sum(offerings) offerings,sum(empty) without_service,count(*) plans from gap"
        ),
        sources=rows(
            "select count(distinct url) endpoints,count(distinct sha) digests from source where url!=''"
        ),
        failures=rows("""select reason,count(*) attempts,count(distinct url) endpoints from attempts
            where reason is not null group by reason order by attempts desc"""),
        unresolved=rows("""select f.reason,count(*) endpoints,coalesce(i.plans,0) plans,
            coalesce(i.offerings,0) offerings,coalesce(i.empty,0) empty,coalesce(i.proxy,0) proxy
            from failure f left join impact i using(reason) group by f.reason order by proxy desc"""),
        workers=rows(
            "select stage,status,reason,count(*) tasks,round(sum(seconds),2) seconds from job group by 1,2,3"
        ),
        hospital=rows("""select count(*) states,sum(json_extract(result,'$.rows')) prices,sum(json_extract(result,'$.counties')) counties
            from job where stage='hospital' and status='done'"""),
        priorities=rows("""select state,carrier,network,count(*) offerings,round(sum(weight*(denominator-services)/denominator)) proxy_gap
        from offering group by state,carrier,network order by proxy_gap desc limit 10"""),
    )
    if db.execute("select 1 from sqlite_master where name='billing_review'").fetchone():
        result["billing_review"] = (
            rows("""select action,count(*) sources,round(sum(seconds),2) worker_seconds,
            sum(r.bytes) stored_bytes from billing_review r left join billing_probe using(sha) group by action""")
        )
    if db.execute("select 1 from sqlite_master where name='triage_probe'").fetchone():
        result["triage_summary"] = rows("""select finding,pattern,count(*) sources,
            round(sum(seconds),2) worker_seconds from triage_probe group by 1,2 order by 3 desc""")
    if db.execute(
        "select 1 from sqlite_master where name='multipart_result'"
    ).fetchone():
        result["separate_multipart_checks"] = (
            rows("""select distinct folder,clinicians,units,new_units
            from multipart_result join multipart_review using(folder,score)
            where score=(select version from imported where name='score')""")
        )
    from scripts.marketplace_extensions import progress

    result["expanded"], result["confirmed_by_basis"] = progress(db, score)
    from scripts.marketplace_any_scope import apply as reconcile_any

    if db.execute("select 1 from imported where name='admissions'").fetchone():
        reconcile_any(db, result["expanded"])
    result["identity_corrections"] = rows(
        "select state,count(*) listings,count(distinct plan) plans from identity_change group by state"
    )
    result["expanded"]["original_plan_keys"] = result["expanded"]["plans"]
    result["expanded"]["plans"] = db.execute(
        "select count(distinct plan) from canonical_offering"
    ).fetchone()[0]
    result["frozen_any_price_including_inferred"] = result[
        "any_price_including_inferred"
    ]
    result["any_price_including_inferred"] = {
        k: result["expanded"]["any_price_" + k] for k in ("plans", "offerings")
    }
    result["verified_negotiated_rate_links_gained"] = sum(
        r["services"]
        for r in result["confirmed_by_basis"]
        if r["basis"] == "negotiated"
    )
    from scripts.marketplace_listing_quality import refresh, summarize

    if not stats.get("running"):
        refresh(db)
        if db.execute(
            "select 1 from sqlite_master where name='rate_overlap_hold'"
        ).fetchone():
            from scripts.marketplace_acnext_fl import audit as acnext_audit
            from scripts.marketplace_ambetter_choices import apply as reviewed_choices
            from scripts.marketplace_ambetter_ky_choices import apply as ky_choices
            from scripts.marketplace_ambetter_office import apply as held_offices

            result["rate_review"] = {
                "three_id_floor": reviewed_choices(db),
                "ky_three_id_floor": ky_choices(db),
                "fl_67926": acnext_audit(db)["summary"],
                "held_offices": held_offices(db),
                "scope": "Old price totals lack row attribution. Recount only independently screened product links for these networks. Recounted services can overlap prior services.",
                "markets": rows("""select h.state,count(*) listings,sum(h.services) original_units,
                   sum(b.current_services) screened_units,sum(h.services>0 and b.current_services=0) lost_last,
                   sum(h.services=0 and b.current_services>0) first_service
                   from rate_overlap_hold h join current_basket b on b.plan=h.plan_id and b.state=h.state
                   and b.county=h.county and b.network=h.network group by h.state order by 1"""),
            }
            if db.execute(
                "select 1 from sqlite_master where name='fee_overlap_hold'"
            ).fetchone():
                from scripts.marketplace_bcbstx_choices import apply as tx_choices
                from scripts.marketplace_missing_rules import summary as held_rules
                from scripts.marketplace_oscar_choices import PIN as oscar_pin
                from scripts.marketplace_oscar_choices import apply as oscar_choices
                from scripts.national_release import hashfile

                source = Path(
                    db.execute(
                        "select version from imported where name='participation'"
                    ).fetchone()[0]
                )
                if hashfile(source / "manifest.json") == oscar_pin:
                    from scripts.marketplace_missing_rules import site_reviews

                    result["rate_review"]["oscar_three_id_floor"] = oscar_choices(db)
                    result["rate_review"]["held_site_reviews"] = site_reviews(db)
                result["rate_review"]["tx_three_id_floor"] = tx_choices(db)
                result["rate_review"]["missing_service_rules"] = held_rules()
                result["rate_review"]["fee_exclusions"] = (
                    rows("""select h.state,count(*) affected_units,
                   sum(h.price_links-v.price_links) withheld_links from fee_overlap_hold h join verified_unit v
                   using(state,county,plan,network,code,billing_class,basis,sha) group by h.state order by 1""")
                )
        result["current_basket"] = summarize(db, score["national_selections"])
        from scripts.marketplace_discovery import REVIEW

        if REVIEW:
            from scripts.marketplace_directory_queue import build as directory_queue
            from scripts.marketplace_exposure import measure

            if db.execute("select 1 from sqlite_master where name='market_conflict'").fetchone():
                result["rate_review"]["market_conflicts"] = rows("""select m.*,count(distinct plan_id) plans,count(*) listings,sum(h.services>0) priced_before,sum(h.services) prior_keys
                    from market_conflict m join rate_overlap_hold h using(network) group by m.network""")
            for table in ("la_market_hold","variant_market_hold","variant_only_hold"):
                if db.execute("select 1 from sqlite_master where name=?",(table,)).fetchone():
                    source_field = "source_list_sha" if table=="variant_only_hold" else "source_sha"
                    result["rate_review"][table] = rows(f"""select m.plan,m.network,m.{source_field},m.index_sha,m.reason,
                        count(h.county) held_listings,coalesce(sum(h.services>0),0) priced_before,coalesce(sum(h.services),0) prior_keys
                        from {table} m left join rate_overlap_hold h on m.plan=h.plan_id and m.network=h.network
                        group by m.plan order by m.plan""")
            reviewed = []
            result["medical_exposure"] = measure(db)
            if db.execute("select 1 from imported where name='preliminary_areas'").fetchone():
                from scripts.marketplace_il_uhc_formulary import stage

                result["illinois_rx"] = stage(db)
                from scripts.marketplace_acnext_rules import compact as tier_rules
                from scripts.marketplace_ga_retail import load as retail
                from scripts.marketplace_uhc_rx_compare import PINS
                from scripts.marketplace_uhc_rx_compare import load as compare_rx

                result["georgia_retail"] = retail(db)[1]
                result["uhc_rx_comparison"] = compare_rx(db)
                from scripts.marketplace_hcsc_rules import compact as hcsc
                from scripts.marketplace_uhc_pharmacy import load as optum
                from scripts.marketplace_uhc_pharmacy import roster

                result["optum_retail"] = optum(db)
                reviewed.extend((result["optum_retail"]["sha"],pid,"optum_retail") for ids in roster(db)[1].values() for pid in ids)
                hcsc_rules = hcsc(db)
                result["hcsc_rules"] = {k:v for k,v in hcsc_rules.items() if k!="plans"}
                reviewed.extend((row["sha"],pid,"hcsc_rules") for pid,row in hcsc_rules["plans"].items())
                from scripts.marketplace_categories import compact as categories

                from scripts.marketplace_observations import review as observation_review

                result["observations"] = observation_review(db)
                from scripts.marketplace_filter_review import refresh as refresh_filters

                result["filter_review"] = refresh_filters(db, result["observations"] is not None)
                from scripts.marketplace_maine_zero import audit as maine_zero

                zero = maine_zero()
                db.execute("drop table if exists maine_zero")
                db.execute("create table maine_zero(variant text primary key, payload text not null)")
                db.executemany("insert into maine_zero values(?,?)",[(v,json.dumps(r,sort_keys=True)) for v,r in zero["variants"].items()])
                result["maine_zero"] = {**{k:v for k,v in zero.items() if k!="variants"}, "documents": {v:r["sha256"] for v,r in zero["variants"].items()}}
                category_data = categories(db)
                reviewed.extend(category_data["reviewed"])
                result["pharmacy_categories"] = category_data["summary"]
                db.execute("drop table if exists pharmacy_categories")
                db.execute("create table pharmacy_categories(variant text primary key,payload text not null)")
                db.executemany("insert into pharmacy_categories values(?,?)",
                    [(r["variant"],json.dumps(r,sort_keys=True)) for r in category_data["plans"].values()])
                rules = tier_rules(db)
                db.execute("drop table if exists pharmacy_design")
                db.execute("create table pharmacy_design(variant text primary key, issuer_group text, payload text)")
                db.executemany("insert into pharmacy_design values(?,?,?)",[(r["variant"],group,json.dumps(r)) for group,package in (("hcsc",hcsc_rules),("acnext",rules)) for r in package["plans"].values()])
                result["acnext_rules"] = {k:v for k,v in rules.items() if k!="plans"}
                for key in ("georgia_retail","illinois_rx"):
                    data = result[key]
                    reviewed.extend((data["sha"], pid, key) for pid in data["plans"])
                reviewed.extend((row["sha"],pid,"acnext_rules") for pid,row in rules["plans"].items())
                reviewed.extend((PINS[state][2],pid,"uhc_rx_comparison")
                    for state,pid in db.execute("select distinct state,plan from current_basket where carrier='UnitedHealthcare'")
                    if state in PINS)
            result["directory_review"] = directory_queue(db,reviewed)
    if db.execute(
        "select 1 from sqlite_master where name='preliminary_area'"
    ).fetchone():
        result["preliminary_only"] = (
            rows("""select a.state,count(distinct a.plan) plans,count(*) candidate_pairs,
        sum(a.partial) partial,sum(a.scheduled) scheduled,count(o.plan) existing_pairs,count(r.plan) previous_leads,
        count(case when o.plan is null and r.plan is null then 1 end) additional_leads
        from preliminary_area a left join canonical_offering o using(state,plan,county)
        left join area_review r using(plan,county) group by a.state order by a.state""")
        )
    from scripts.marketplace_coordination import save_progress

    save_progress(db, DEST, result)
    if not stats.get("running"):
        print(json.dumps(result), flush=True)

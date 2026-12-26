"""Per-digest review priorities for local directory reuse, with no coverage credit."""

from scripts.marketplace_directory_inventory import apply


def build(db, reviewed=()):
    meta = apply(db)
    db.execute("drop table if exists directory_checked")
    db.execute("""create table directory_checked(
        digest text,plan text,scope text,primary key(digest,plan,scope))""")
    db.executemany("insert or ignore into directory_checked values(?,?,?)", reviewed)
    db.execute("drop table if exists directory_priority")
    db.execute("""create table directory_priority as
        with active as (
          select state,canonical_plan plan,count(*) listings,sum(current_services=0) empty,
            sum(case when current_services=0 then coalesce(weight,0) else 0 end) empty_proxy
          from current_basket group by state,canonical_plan
        ), eligible as (
          select distinct declared_sha digest,kind,bytes,state,plan
          from directory_file join directory_lead using(name)
          where year=2027 and reason is null and bytes>0 and declared_sha is not null
        ), kinds as (
          select digest,group_concat(kind) kinds from (select distinct digest,kind from eligible order by digest,kind) group by digest
        ), review as (
          select digest, count(distinct state) markets,
            count(*) plans, sum(listings) listings, sum(empty) empty, round(sum(empty_proxy),2) empty_proxy,
            max(bytes) bytes,
            sum(exists(select 1 from directory_checked c where c.digest=unique_keys.digest
               and c.plan=unique_keys.plan)) screened,
            sum(case when not exists(select 1 from directory_checked c where c.digest=unique_keys.digest
               and c.plan=unique_keys.plan) then empty_proxy+empty*0.001 else 0 end) pending_weight
          from (select digest,state,plan,max(bytes) bytes
                from eligible group by digest,state,plan) unique_keys
          join active using(state,plan) group by digest
        )
        select *,round(pending_weight/(1.0+bytes/100000000.0),4) priority from review join kinds using(digest)""")
    db.execute("create unique index directory_reuse_key on directory_priority(digest)")
    cur = db.execute(
        "select * from directory_priority where empty>0 and screened<plans order by priority desc,digest limit 15"
    )
    meta["top"] = [dict(zip([c[0] for c in cur.description], r)) for r in cur]
    meta["matched_digests"] = db.execute(
        "select count(*) from directory_priority"
    ).fetchone()[0]
    (
        meta["reviewed_digest_plans"],
        meta["fully_screened_digests"],
        meta["remaining_digest_plans"],
    ) = db.execute(
        "select coalesce(sum(screened),0),coalesce(sum(screened=plans),0),coalesce(sum(plans-screened),0) from directory_priority"
    ).fetchone()
    meta["scope"] = (
        "File metadata. Subtract only exact plan and digest reviews from first-pass priority. A screening does not resolve conflicts. No new retrieval or price credit. Count each canonical listing once per digest. Never sum across files. Priorities use empty listing proxy weight, nominal 100 MB/s and 1 second startup."
    )
    return meta

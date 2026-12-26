"""Private, no-spill screen on TX multi-place conflict recovery. No admission."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_choices as bc
from scripts import marketplace_oscar_overlap as oscar
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

PIN = "733d2a2e4cee776a0df88bbdec126b12b373a7d76dc2620942cc7c2164750ecd"
KEY = bc.KEY


def view(db, name, path, pin):
    oscar.checked(path, pin)
    db.read_parquet(str(path)).create_view(name)


def counts(db):
    result = {}
    for name, sql in [
        ("all", "from rejected"),
        ("explicit", "from rejected where service_codes<>'CSTM-00'"),
        ("provisional", "from provisional"),
        ("absent_pair", "from provisional anti join survivors using(plan_id,county)"),
        (
            "absent_other_support",
            "from provisional anti join survivors using(plan_id,county,code)",
        ),
    ]:
        result[name] = db.execute(
            f"select count(*),count(distinct(plan_id,county,code)),count(distinct(plan_id,county)) {sql}"
        ).fetchall()[0]
    return result


def bcbs_panel(db, tag):
    folder, pin = bc.REPORTS[tag]
    report = bc.audit.META.parent / folder
    meta = json.loads(oscar.checked(report / "manifest.json", pin))
    evidence = json.loads(
        oscar.checked(bc.audit.META / f"{tag}-evidence.json", bc.audit.PANELS_SHA[tag])
    )
    for t in ("overlap", "rejected"):
        f = t + ".parquet"
        view(db, t, report / f, meta["files"][f])
    for t in ("supported", "catalog"):
        f = f"{tag}-{t}.parquet"
        view(db, t, bc.audit.META / f, evidence["files"][f])
    view(db, "idmap", bc.IDENTITY, evidence["identity"])
    q = db.execute
    q(f"""create temp table survivors as with known as (
    select s.*,s.as_of::date directory_date,s.expires expiration_date,i.provider,i.city
    from supported s join idmap i using(county,provider_id)
    where regexp_full_match(s.npi::varchar,'1[0-9]{{9}}')
    ), remaining as (select distinct county,code from known anti join rejected using({KEY}))
    select distinct plan_id,county,code from remaining join catalog using(county)""")
    q(f"""create temp table provisional as with display as (
    select o.*,i.provider,i.city,as_of::date directory_date,expires expiration_date
    from overlap o join idmap i using(county,provider_id)),
    blocked as (select distinct {KEY},unnest(overlapping) pos from display),
    possible as (select distinct {KEY},unnest(scope) pos from display where len(scope)>len(overlapping)),
    clean as (from possible anti join blocked using({KEY},pos))
    select r.*,pos from rejected r join clean using({KEY})""")
    return dict(
        counts(db),
        remaining_scopes=q(
            "select distinct county,code,role,list(distinct pos order by pos) from provisional group by all order by all"
        ).fetchall(),
    )


def neutral(db):
    """Audit same-NPI, same-EIN alternatives without guessing a POS for CSTM-00."""
    q = db.execute
    q("""create temp table neutral as with alternatives as (
        select r.*,a.billing_code_type kind, b.billing_code_type other_kind,
        o.setting peer_setting,o.service_codes peer_places,o.expires peer_expires,
        abs(o.negotiated_rate*100-r.cents)>0.000001 and o.negotiated_rate>0 different
        from reviewed r join offers o using(npi,ein,code)
        join rates a on a.rate_group_id=r.rate_group_id and a.billing_code=r.code
            and a.service_codes=r.service_codes and abs(a.negotiated_rate*100-r.cents)<0.000001
        join rates b on b.rate_group_id=o.rate_group_id and b.billing_code=o.code
            and b.service_codes=o.service_codes and b.setting=o.setting
            and b.negotiated_rate=o.negotiated_rate
        where r.service_codes='CSTM-00')
        select plan_id,county,code,provider,city,role,cents,directory_date,expiration_date,service_codes,
        bool_or(different) competing,
        bool_or(different and kind=other_kind and setting=peer_setting and peer_expires=expires) peer,
        bool_or(different and kind=other_kind and setting=peer_setting and peer_expires=expires
         and peer_places='CSTM-00') neutral_peer,
        bool_or(different and kind=other_kind and setting=peer_setting and peer_expires=expires
         and list_has_any(scope,string_split(peer_places,','))) compatible_peer,
        bool_or(different and kind<>other_kind) type_delta
        from alternatives join rules using(code,role,service_codes)
        group by all""")
    require(
        not q(f"""from rejected anti join neutral using(plan_id,{KEY})
         where service_codes='CSTM-00' limit 1""").fetchall(),
        "Unexplained wildcard",
    )
    residual = q(f"""with display as (
      select r.*,count(distinct cents) over w n_amounts,count(distinct ein) over w n_bills,
       bool_and(coalesce(agrees,false)) over w consistent
      from reviewed r window w as(partition by county,provider,city,code,role)),
    residual as (from display semi join (from neutral where not competing)
      using(plan_id,{KEY})),
    reasons as (
      select r.*,o.negotiated_rate,
        o.service_codes other_places,o.ein other_bill
      from residual r join offers o using(npi,code) where o.ein=r.ein)
    select county,code,role,n_amounts,n_bills,agrees,consistent,
      count(distinct plan_id),count(distinct npi),
      count(distinct(plan_id,county,code)) filter(where not exists
        (select 1 from survivors s where s.plan_id=reasons.plan_id and s.county=reasons.county and s.code=reasons.code)),
      min(negotiated_rate),max(negotiated_rate),list(distinct other_places)
      from reasons group by all order by all""").fetchall()
    return {
        "residual_county_code": residual,
        "labels": [
            "rows",
            "distinct_services",
            "positive_conflict",
            "matching_type_setting_expiry",
            "neutral_competitor",
            "role_compatible_explicit_competitor",
            "type_delta",
            "only_disjoint_explicit_or_other",
        ],
        "audit": q(
            """select count(*),count(distinct(plan_id,county,code)),countif(competing),countif(peer),countif(neutral_peer),countif(compatible_peer),countif(type_delta),countif(not neutral_peer and not compatible_peer) from neutral"""
        ).fetchall()[0],
        "scope": q(
            "select distinct kind,setting,expires::varchar from (select r.setting,r.expires,a.billing_code_type kind from reviewed r join rates a using(rate_group_id) where r.service_codes='CSTM-00') order by all"
        ).fetchall(),
        "role": q(
            "select role,count(*),countif(neutral_peer),countif(compatible_peer) from neutral group by all order by all"
        ).fetchall(),
    }


def oscar_panel(db, base, name):
    path = base / "oscar-overlap-1zj_ifnk"
    record = json.loads(oscar.checked(path / "manifest.json", PIN))["TX"]
    folder, pin, proofpin = oscar.PANELS[name]
    meta = json.loads(oscar.checked(base / folder / f"{name}-evidence.json", pin))
    src = Path(meta["source"])
    proof = json.loads(oscar.checked(src / "evidence.json", proofpin))
    require(src.name == meta["sha256"] == proof["inputs"]["digest"], "Wrong panel")
    view(db, "rejections", path / "TX/rejected.parquet", record["rejected_sha256"])
    view(
        db,
        "survivors",
        path / "TX/participation.parquet",
        record["participation_sha256"],
    )
    q = db.execute
    q(
        "create temp table rejected as from rejections where source_sha=? and network=?",
        [src.name, meta["network"]],
    )
    q(
        "create temp table provisional as select *,null::varchar pos from rejected limit 0"
    )
    if not q(
        "select 1 from rejected where service_codes<>'CSTM-00' limit 1"
    ).fetchall():
        return counts(db)
    view(
        db,
        "billing",
        Path(meta["stage"]) / "providers.parquet",
        meta["candidate"]["providers.parquet"],
    )
    f = f"{name}-supported.parquet"
    view(db, "e", base / folder / f, meta["files"][f])
    for t in ("providers", "rates", "rate_providers"):
        f = t + ".parquet"
        view(db, t, src / f, proof["hashes"][f])
    q(f"""create temp table evidence as with expanded as (
    select e.* exclude(city),b.city,b.provider,as_of::date directory_date,expires expiration_date
    from e join billing b using(county,provider_id))
    from expanded semi join rejected using(plan_id,{KEY})""")
    require(
        not q(
            f"from rejected anti join evidence using(plan_id,{KEY}) limit 1"
        ).fetchall(),
        "Missing Oscar witness",
    )
    oscar.screen(db)
    q(
        "create temp table rules(code varchar,role varchar,service_codes varchar,scope varchar[])"
    )
    db.executemany(
        "insert into rules values(?,?,?,?)",
        [
            (
                c,
                r,
                p,
                bc.audit.role_pos(
                    c,
                    r,
                    p if p != "CSTM-00" else ",".join(f"{i:02}" for i in range(1, 100)),
                ),
            )
            for c, r, p in q(
                "select distinct code,role,service_codes from evidence"
            ).fetchall()
        ],
    )
    # Test the widest possible recovery from splitting each displayed Oscar term.
    # A wildcard/invalid competing scope conflicts everywhere. Keep all billing
    # groups of this NPI in view, including alternative tax identities.
    q(
        """create temp table places as select *,unnest(scope) pos from reviewed join rules using(code,role,service_codes) where service_codes<>'CSTM-00'"""
    )
    q("""create temp table checked as
    select p.*,bool_or(o.provider_group_id=p.provider_group_id and o.rate_group_id=p.rate_group_id
        and o.expires=p.expires and o.service_codes=p.service_codes and o.setting='both') exact_match,
        bool_and(coalesce(o.ein=p.ein and o.negotiated_rate>0 and abs(o.negotiated_rate*100-p.cents)<0.000001,false)) stable,
        bool_and(coalesce(o.negotiated_rate>0 and abs(o.negotiated_rate*100-p.cents)<0.000001,false)) filter(where o.ein=p.ein) same_biller
    from places p left join offers o on o.code=p.code and o.npi=p.npi and
        (not coalesce(regexp_full_match(o.service_codes,'[0-9]{{2}}(,[0-9]{{2}})*'),false)
        or list_contains(string_split(o.service_codes,','),p.pos)) group by all""")
    q(f"""insert into provisional with
    eligible as (select {KEY},plan_id,pos from checked
        window w as(partition by county,provider,city,code,role,pos)
        qualify bool_and(coalesce(exact_match and stable,false)) over w
        and count(distinct ein) over w=1 and count(distinct cents) over w=1)
    select distinct r.*,pos from rejected r join eligible using(plan_id,{KEY})""")
    return dict(
        counts(db),
        neutral=neutral(db),
        archive_bytes=(
            base.parents[1] / "archive/blobs" / src.name[:2] / (src.name + ".json.zst")
        )
        .stat()
        .st_size,
        same_biller_only=q(
            "select count(distinct(plan_id,county,code)) from checked where exact_match and same_biller"
        ).fetchall()[0][0],
        multi=q(
            "select count(*) from rejected join rules using(code,role,service_codes) where len(scope)>1 and service_codes<>'CSTM-00'"
        ).fetchall()[0][0],
    )


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(1_000_000) as root:
        report = {
            "description": "Rows, plan-county-code, plan-county. Provisional counts split by role-compatible place. Prior evidence only. No admissions."
        }
        for tag in [*bc.REPORTS, "EPO", "HMO"]:
            with duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "130MB",
                    "max_temp_directory_size": "0GB",
                }
            ) as db:
                report[tag] = (
                    bcbs_panel(db, tag)
                    if tag in bc.REPORTS
                    else oscar_panel(db, root / "reports/national-discovery", tag)
                )
                print(tag, report[tag], flush=True)
        out = (
            Path(
                tempfile.mkdtemp(
                    prefix="other-pos-",
                    dir=data_directory(
                        root / "reports/national-coordination/integration"
                    ),
                )
            )
            / "review.json"
        )
        out.write_text(json.dumps(report, indent=2) + "\n")
        print(out)


if __name__ == "__main__":
    main()

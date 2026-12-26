"""Bounded retrospective TX 64721 screen. No publication, admission or full-archive claims."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts import marketplace_bcbstx_choices as bc
from scripts import marketplace_bcbstx_distance as locations
from scripts.national_registry import REG
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation


def limited(db, path, col, low, high, cap):
    size = db.execute(
        """with g as (select row_group_id from parquet_metadata(?) where path_in_schema=?
     and (try_cast(stats_min_value as bigint) is null or try_cast(stats_max_value as bigint) is null or
      (try_cast(stats_min_value as bigint)<=? and try_cast(stats_max_value as bigint)>=?)))
     select sum(total_compressed_size) from parquet_metadata(?) semi join g using(row_group_id)""",
        [str(path), col, high, low, str(path)],
    ).fetchall()[0][0]
    require(size and size <= cap, "Unexpected projected size")
    return size


def panel(d, tag):
    q = d.execute
    folder, pin = bc.REPORTS[tag]
    folder = bc.audit.META.parent / folder
    report = folder / "manifest.json"
    receipt = bc.audit.META / f"{tag}-evidence.json"
    require(
        hashfile(report) == pin and hashfile(receipt) == bc.audit.PANELS_SHA[tag],
        "Input drift",
    )
    report = json.loads(report.read_bytes())
    meta = json.loads(receipt.read_bytes())
    source = Path(meta["source"])
    proof = json.loads((source / "evidence.json").read_bytes())
    require(
        proof["inputs"]["digest"] == source.name == bc.audit.PANELS[tag][-1],
        "Wrong panel",
    )
    for name, path, digest in [
        (
            "overlap_rows",
            folder / "overlap.parquet",
            report["files"]["overlap.parquet"],
        ),
        ("identity_map", bc.IDENTITY, meta["identity"]),
        ("rates", source / "rates.parquet", proof["hashes"]["rates.parquet"]),
        ("held", source / "held.parquet", proof["hashes"]["held.parquet"]),
    ]:
        require(
            path.stat().st_size < 2_000_000 and hashfile(path) == digest,
            "Projection drift",
        )
        d.read_parquet(str(path)).create_view(name, replace=True)
    q("""create or replace temp table targets as select o.*,i.org,i.provider,i.city
        from overlap_rows o join identity_map i using(provider_id,county)
        where o.code='64721' and len(scope)>len(overlapping)""")
    ids = q("select distinct provider_group_id from targets").fetchall()
    require(len(ids) == (1 if tag == "BFT" else 3), "Unexpected group count")
    lo, hi = q(
        "select min(rate_group_id),max(rate_group_id) from rates where billing_code='64721'"
    ).fetchall()[0]
    refs = source / "rate_providers.parquet"
    provider = source / "providers.parquet"
    size = limited(d, refs, "rate_group_id", lo, hi, 7000000)
    q(
        """create or replace temp table linked as from read_parquet(?) where rate_group_id between ? and ?""",
        [str(refs), lo, hi],
    )
    q("""create or replace temp table peers as
      select t.county,t.provider_group_id,t.npi,r.*,h.rate_group_id is not null unresolved,
        r.rate_group_id=t.rate_group_id selected_rate,
        r.rate_group_id=t.other_rate competing_rate
      from targets t join linked l using(provider_group_id) join rates r on r.rate_group_id=l.rate_group_id
      left join (select distinct rate_group_id from held) h on h.rate_group_id=r.rate_group_id
      where r.billing_code='64721'""")
    q(
        """create or replace temp table members(provider_group_id bigint,npi varchar,tin varchar,tin_type varchar,business_name varchar)"""
    )
    for (gid,) in ids:
        size += limited(d, provider, "provider_group_id", gid, gid, 5000000)
        q(
            """insert into members select provider_group_id,npi,tin,tin_type,business_name from read_parquet(?) where provider_group_id=?""",
            [str(provider), gid],
        )
    q(
        """insert into candidates select ?,t.county,t.npi::varchar,t.provider,t.city from targets t""",
        [tag],
    )
    return {
        "source": source.name,
        "projection_group_bytes": size,
        "clinician_link": q("""select t.county,count(*),count(distinct m.npi),count(distinct m.tin),
        countif(t.npi::varchar=m.npi and m.tin_type='ein' and t.org='t'||replace(m.tin,'-','')),
        bool_or(regexp_replace(upper(t.provider),'[^A-Z0-9]','','g')=regexp_replace(upper(m.business_name),'[^A-Z0-9]','','g'))
        from targets t join members m using(provider_group_id) group by all order by all""").fetchall(),
        "peer_terms": q("""select billing_code_type,billing_class,setting,negotiated_type,negotiation_arrangement,modifiers,
        expiration_date,service_codes,negotiated_rate,unresolved,selected_rate,competing_rate,count(distinct county) from peers group by all order by all""").fetchall(),
    }


def main():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(200000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "130MB",
                "max_temp_directory_size": "0GB",
            }
        ) as d,
    ):
        q = d.execute
        q(
            "create temp table candidates(panel varchar,county varchar,npi varchar,provider varchar,city varchar)"
        )
        output = {tag: panel(d, tag) for tag in bc.REPORTS}
        q(
            """create temp table registry as
         select r.npi,r.county,upper(trim(r.city)) city,r.postal,r.tax,r.kind
         from read_parquet(?) r semi join candidates c using(npi)
         where r.state='TX'""",
            [str(REG / "registry.parquet")],
        )
        output["clinical"] = (
            q("""select c.county,r.tax,r.kind,count(distinct c.panel),count(distinct c.npi)
         from candidates c left join registry r on r.npi=c.npi and c.county=r.county and upper(trim(c.city))=r.city
         group by all order by all""").fetchall()
        )
        dac = locations.load(locations.PROJECTED)
        require(
            dac["source"] == locations.DAC_SHA and dac["panels"] == bc.audit.PANELS_SHA,
            "Wrong DAC receipt",
        )
        needed = {n for (n,) in q("select distinct npi from candidates").fetchall()}
        q(
            "create temp table dac(npi varchar,practice varchar,postal varchar,city varchar,address varchar)"
        )
        subset = [row for row in dac["rows"] if row[0] in needed]
        if subset:
            d.executemany("insert into dac values (?,?,?,?,?)", subset)
        output["dac_matches"] = (
            q("""select c.county,count(distinct practice),count(distinct address)
            from candidates c join registry r using(npi,county)
            left join dac a on a.npi=r.npi and a.city=r.city and a.postal=r.postal group by all order by all""").fetchall()
        )
        output["limits"] = (
            "Group-only peer check plus prior same-NPI/EIN overlap projection. Large parent tables read by targeted row groups without full rehash. No clinical service or facility participation inference."
        )
        dest = (
            Path(
                tempfile.mkdtemp(
                    prefix="bcbstx64721-",
                    dir=data_directory(
                        root / "reports/national-coordination/integration"
                    ),
                )
            )
            / "review.json"
        )
        dest.write_text(json.dumps(output, indent=2, default=str) + "\n")
        print(dest, output)


if __name__ == "__main__":
    main()

"""Frozen EXGN listing census. No amount, provider, or current coverage claims."""

import json
import tempfile
from pathlib import Path

import duckdb

from benefitpredict._inpatient import INPATIENT
from scripts.marketplace_admission_originals import LOSS, OUT, PINS
from scripts.marketplace_any_scope import LINK_SHA, SCORE_SHA
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

SCORE = ROOT / "reports/basket-5nklk3w3"
LINKS = ROOT / "reports/national-discovery/admission-links-3i9iwul7/facilities.parquet"
BROAD = ROOT / "staging/broad-20261223/release"
NORMAL = ROOT / "normalized/national-20261220"


def stamp(path):
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def rows(cur):
    names = [c[0] for c in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def build(d, out):
    q = d.execute
    report = SCORE / "report.json"
    require(
        hashfile(report) == SCORE_SHA
        and hashfile(LOSS) == PINS[0]
        and hashfile(LINKS) == LINK_SHA,
        "Receipt drift",
    )
    meta = json.loads(report.read_bytes())
    for name in ["measures", "basket"]:
        path = SCORE / (name + ".parquet")
        require(hashfile(path) == meta["files"][path.name], "Score table drift")
        d.read_parquet(str(path)).create_view(name)
    q(
        """create table lost as select state,plan as plan_id,county from read_csv(?,all_varchar=true) where reason='exgn_held'""",
        [str(LOSS)],
    )
    q(
        """create table frame as select state,plan_id,county,network,original_status,evidence,sha
        from lost join (from measures where candidate) using(state,plan_id,county)
        join (select distinct state,route as network,sha from read_parquet(?) where route is not null) using(state,network)""",
        [str(LINKS)],
    )
    require(
        q("select count(*),count(distinct(state,plan_id,county)) from frame").fetchone()
        == (5517, 5517),
        "Frame drift",
    )
    sources = {}
    q("""create table by_code(state varchar,network varchar,county varchar,sha varchar,code varchar,
       source_scope varchar,systems varchar,in_basket boolean,n bigint,negotiated bigint)""")
    for state, network, sha in q(
        "select distinct state,network,sha from frame order by all"
    ).fetchall():
        require(sha in INPATIENT and state not in sources, "Unexpected route")
        if state in meta["integrated"]:
            require(state in {"TX", "FL"}, "Check supplemental path")
            folder = (
                ROOT
                / "staging/national-coverage"
                / meta["billing"]["candidate"]
                / state
            )
            receipt = folder / "snapshot.json"
            require(
                json.loads(receipt.read_bytes())["sha256"]
                == meta["integrated"][state]["sha256"],
                "Supplement drift",
            )
        else:
            folder = BROAD / state
            receipt = folder / "data.json"
        declared = json.loads(receipt.read_bytes())
        require(declared["state"] == state, "Wrong release")
        release = folder / "prices.parquet"
        raw = NORMAL / sha / "rates.parquet"
        marks = [stamp(f) for f in (release, raw)]
        q(
            """create or replace temp table systems as
           select billing_code,billing_code_type,count(*) n from read_parquet(?) group by all""",
            [str(raw)],
        )
        source_counts = rows(
            q("""select billing_code_type,length(billing_code) digits,count(*) codes,sum(n)::bigint terms
                            from systems group by all order by all""")
        )
        q("""create or replace temp table codes as with eligible as (
             select case when billing_code_type='MS-DRG' then 'MS-DRG-'||billing_code else billing_code end code,billing_code_type
             from systems where (billing_code_type='MS-DRG' and length(billing_code)=3)
             or (upper(billing_code_type) in ('CPT','HCPCS','HCPCS/CPT','CPT/HCPCS') and length(billing_code)=5))
             select code,string_agg(distinct billing_code_type,',' order by billing_code_type) systems from eligible group by code""")
        q(
            """insert into by_code with locations as (
              select distinct state,network,county,sha from frame where state=?),
              compact as (select network,county,code,basis,sources from read_parquet(?) where network=?)
           select state,network,county,sha,code,
              case when sources=[sha] then 'only route'
                   when list_contains(sources,sha) then 'mixed'
                   when coalesce(len(sources),0)=0 then 'no digest' else 'other' end,
              coalesce(systems,'unmatched'),basket.code is not null,count(*),countif(basis='negotiated')
           from compact join locations using(network,county) left join codes using(code) left join basket using(code)
           group by all""",
            [state, str(release), network],
        )
        require(marks == [stamp(f) for f in (release, raw)], "Data drift")
        sources[state] = {
            "sha": sha,
            "release": str(release),
            "declared_price_sha": declared["sha256"]["prices.parquet"],
            "receipt_sha": hashfile(receipt),
            "raw": str(raw),
            "stamps": marks,
            "systems": source_counts,
        }
        print(
            state,
            q("select count(*),sum(n) from by_code where state=?", [state]).fetchone(),
            flush=True,
        )
        q(
            "copy (from by_code order by all) to ? (format parquet,compression zstd)",
            [str(out / (state + ".parquet"))],
        )
        q("drop table by_code")
        q(
            "create table by_code as from read_parquet(?) limit 0",
            [str(out / (state + ".parquet"))],
        )
    q("drop table by_code")
    d.read_parquet(
        [str(out / (state + ".parquet")) for state in sorted(sources)]
    ).create_view("by_code")
    for state in sorted(sources):
        q(
            (
                "create table locations as "
                if state == min(sources)
                else "insert into locations "
            )
            + """select state,network,county,sha,
      count(*) codes,countif(in_basket) basket_codes,
      countif(starts_with(code,'MS-DRG-')) drg_codes,
      countif(systems='CPT') cpt_codes,
      countif(systems='HCPCS') hcpcs_codes,
      countif(systems='unmatched') unmatched_codes,
      sum(n)::bigint price_rows,sum(negotiated)::bigint negotiated_rows,
      sum(n_exact)::bigint exact_rows,
      sum(n_mixed)::bigint mixed_rows,
      sum(n_other)::bigint other_rows
      from (select state,county,network,sha,code,systems,in_basket,sum(n) n,sum(negotiated) negotiated,
             sum(if(source_scope='only route',n,0)) n_exact,sum(if(source_scope='mixed',n,0)) n_mixed,
             sum(if(source_scope in ('other','no digest'),n,0)) n_other
             from by_code where state=? group by all) group by all""",
            [state],
        )
    q(
        "create table listings as from frame left join locations using(state,network,county,sha)"
    )
    summary = rows(
        q("""select state,count(*) listings,count(distinct county) counties,count(distinct plan_id) plans,
      countif(codes is null) missing,countif(exact_rows>0) exact_digest,countif(mixed_rows>0) mixed,countif(other_rows>0) other,
      countif(cpt_codes>0) cpt,countif(hcpcs_codes>0) hcpcs,countif(drg_codes>0) drg,countif(unmatched_codes>0) unmatched,
      countif(basket_codes>0) basket,countif(negotiated_rows>0) negotiated,
      min(codes) min_codes,max(codes) max_codes,sum(codes)::bigint listing_codes,sum(basket_codes)::bigint listing_basket_codes
      from listings group by grouping sets ((state),()) order by state nulls last""")
    )
    require(summary[-1]["listings"] == 5517, "Unknown listing multiplicity")
    split = rows(
        q("""select systems,source_scope,in_basket,count(distinct code) codes,count(*) network_county_codes,
         sum(n)::bigint price_rows,sum(negotiated)::bigint negotiated_rows from by_code group by all order by all""")
    )
    for name in ["listings"]:
        q(
            "copy (from "
            + name
            + " order by all) to ? (format parquet,compression zstd)",
            [str(out / (name + ".parquet"))],
        )
    result = {
        "private": True,
        "verified_gains": 0,
        "listing_summary": summary,
        "compact": split,
        "status": rows(
            q(
                "select original_status,evidence,count(*) n from frame group by all order by all"
            )
        ),
        "input": {
            "loss": PINS[0],
            "score": SCORE_SHA,
            "links": LINK_SHA,
            "states": sources,
        },
        "outputs": {p.name: hashfile(p) for p in out.glob("*.parquet")},
        "script": hashfile(Path(__file__)),
        "limits": "Network-county compact rows joined to held listings. Code systems inferred by code presence in normalized route file, without amount or group verification. Basket counts ignore inpatient exclusion for comparison only. Source prices use receipt hashes and unchanged file metadata, no full-file rehash. No attribution or eligibility credit.",
    }
    (out / "report.json").write_text(json.dumps(result, indent=2))
    print(summary[-1], split, result["status"], flush=True)


if __name__ == "__main__":
    with (
        reservation(250_000_000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "430MB",
                "max_temp_directory_size": "0B",
                "temp_directory": "",
                "preserve_insertion_order": False,
            }
        ) as db,
    ):
        out = Path(tempfile.mkdtemp(prefix="exgn-legacy-", dir=data_directory(OUT)))
        print(out, flush=True)
        build(db, out)

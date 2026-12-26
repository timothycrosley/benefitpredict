"""Private historical Centene key breadth, never a service-site or price estimate."""

import json
import os
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_alternative_queue import COVERAGE, INDEX, PIN, checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation

LOSS = COVERAGE.parent / "alternative-losses-3_k1vt22"
LOSS_PIN = "1ac675d6de59c3b200e17265148254e9221ff9573b295c65b7da70affc18996c"


def bind(d, view, path, pin):
    require(path.stat().st_size <= 3_000_000 and hashfile(path) == pin, "Source drift")
    d.read_parquet(str(path)).create_view(view, replace=True)


def inputs(d):
    queue = checked(COVERAGE / "summary.json", PIN)
    index = checked(INDEX / "report.json", queue["index"])
    loss = checked(LOSS / "summary.json", LOSS_PIN)
    require(
        len(index) == 27 and len({x["network"] for x in index.values()}) == 27,
        "Unexpected network overlap",
    )
    bind(d, "queue", COVERAGE / "services.parquet", queue["services"])
    bind(d, "loss", LOSS / "crosswalk.parquet", loss["sha256"])
    q = d.execute
    q("""create temp table keys as select q.state,q.plan_id,q.county,q.network,q.code,q.narrow,l.was_lost,l.new_units,l.negotiated
       from queue q join loss l on q.state=l.state and q.plan_id=l.plan and q.county=l.county and q.code=l.code
       where l.panel='Centene' and not q.covered and q.multi and q.baseline is not null
         and (l.network is null or l.network=q.network) and q.narrow=l.narrow""")
    require(
        q(
            "select count(*),count(distinct(plan_id,county,code)),countif(was_lost) from keys"
        ).fetchone()
        == (54690, 54690, 48565),
        "Lost crosswalk drift",
    )
    return index


def score(d, k, meta):
    d.fetchall()
    bind(d, "a", INDEX / (k + ".parquet"), meta["sha"])
    q = d.execute
    q(
        """create or replace temp table witnesses as
      select distinct a.plan_id,a.county,a.code,a.role,a.pos,a.org,a.npi,
         regexp_replace(upper(a.provider),'[^A-Z0-9]','','g') practice,
         a.raw_cents,a.shared_label,a.status='multiple observed amounts' multi
      from a semi join keys using(state,plan_id,county,network,code)
      where a.panel=? and a.source_sha=? and a.network=?
        and a.role_place and a.snapshot is not null and a.unknown=0 and not a.displayable and not a.patient_estimate
        and a.service_site='unverified' and a.plan_scope='product inference' and a.time_scope='historical'
        and a.review!='expanded or new plan' and a.status in ('multiple observed amounts','billing identity only')
        and list_contains(string_split(a.original_places,','),a.pos) and list_contains(a.raw_cents,a.cents)
        and a.raw_cents=list_sort(list_distinct(a.raw_cents)) and a.raw_cents[1]>0
      """,
        [k, meta["source"], meta["network"]],
    )
    # Keep all amounts in the bounds. Exclude uncertain identities only from the
    # conservative organization count. Repeated occurrences never add billers.
    q("""create or replace temp table scores as
       with scoped as (
         select *,regexp_full_match(org,'t[0-9]{9}') and org!='t000000000' valid,
          min(org) over person=max(org) over person solo_npi,
          min(org) over label=max(org) over label solo_label
         from witnesses
         window person as (partition by plan_id,county,code,role,pos,npi),
          label as (partition by plan_id,county,code,role,pos,practice)
       ), measured as (
         select *,valid and multi and not shared_label and practice<>'' and solo_npi and solo_label
           and regexp_full_match(npi,'[12][0-9]{9}') conservative
         from scoped
       )
       select plan_id,county,code,role,pos,
        count(distinct org) filter(valid) billers,
        count(distinct org) filter(conservative) independent_floor,
        count(distinct npi) clinicians,
        count(distinct observed) distinct_cents,min(observed) low_cents,max(observed) high_cents,
        list(distinct observed order by observed) observed_cents,
        bool_or(not multi or shared_label or not solo_npi or not solo_label) identity_caveat
       from measured, unnest(raw_cents) u(observed)
       group by all having bool_or(multi)""")


def records(d, sql):
    cur = d.execute(sql)
    fields = [r[0] for r in cur.description]
    return [dict(zip(fields, r, strict=True)) for r in cur.fetchall()]


def run():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with (
        reservation(36_000_000) as root,
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "265MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        index = inputs(d)
        q = d.execute
        for j, (k, meta) in enumerate(index.items()):
            score(d, k, meta)
            if j == 0:
                q("create temp table combined as from scores")
            else:
                q("insert into combined from scores")
        q("""create temp table breadth as select *,
                high_cents-low_cents width_cents,
                (high_cents-low_cents)*100.0/low_cents width_percent
              from combined join keys using(plan_id,county,code)""")
        require(
            q("""select count(distinct(plan_id,county,code)),count(*)-count(distinct(plan_id,county,code,role,pos)),
          countif(independent_floor>billers or high_cents<=low_cents) from breadth""").fetchone()
            == (54690, 0, 0),
            "Incomplete scope",
        )
        # Rank the qualifying roles separately for each listing-service key.
        q("""create temp table best as select * from breadth
           qualify row_number() over(partition by plan_id,county,code order by
             (independent_floor>=3) desc,(billers>=3) desc,width_percent,independent_floor desc,width_cents,role,pos)=1""")
        summary = {
            "crosswalk": LOSS_PIN,
            "coverage": PIN,
            "credit": 0,
            "scope": "Historical product alternatives only. Listing county, no verified service site, patient amount, or participation. Bounds across all observed eligible amounts within one role and POS, no interpolation. Counts concern withheld alternatives only. Independent floor requires distinct typed billing IDs supported by a distinct clinician and normalized practice label within that scope, excluding shared or identity-only anchors. Common corporate ownership is unknown.",
        }
        for label, condition in [
            ("all", "true"),
            ("prior", "was_lost"),
            ("empty", "was_lost and new_units=0"),
        ]:
            summary[label] = records(
                d,
                f"""select count(*) units,count(distinct(plan_id,county)) listings,countif(narrow) prior_narrow,
             countif(billers>=3) three_billers,countif(independent_floor>=3) three_screened,
             countif(independent_floor>=3 and not identity_caveat) three_without_caveats,
             countif(independent_floor>=3 and width_cents*100<=low_cents*5) within_five,
             countif(independent_floor>=3 and width_cents*100<=low_cents*10) within_ten,
             countif(independent_floor>=3 and width_cents*100<=low_cents*20) within_twenty,
             countif(independent_floor>=3 and width_cents<=1000) within_ten_dollars
             from best where {condition}""",
            )[0]
        summary["leaders"] = records(
            d,
            """select state,code,role,pos,low_cents,high_cents,independent_floor,count(*) units
             from best where was_lost and independent_floor>=3 group by state,code,role,pos,low_cents,high_cents,independent_floor
             order by high_cents/low_cents,independent_floor desc,state,code,role,pos,low_cents limit 20""",
        )
        summary["largest"] = records(
            d,
            """select state,code,role,pos,count(*) units,max(independent_floor) maximum
             from best where was_lost and independent_floor>=3 and width_cents*10<=low_cents group by all
             order by units desc,maximum desc,state,code,role,pos limit 20""",
        )
        summary["thresholds"] = records(
            d,
            """select independent_floor,count(*) units,countif(width_cents*10<=low_cents) within_ten
            from best where was_lost group by all order by independent_floor""",
        )
        out = Path(
            tempfile.mkdtemp(
                prefix="centene-breadth-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        for table in ("breadth", "best"):
            path = out / (table + ".parquet")
            q(
                "copy (select * from "
                + table
                + " order by was_lost desc, (independent_floor>=3) desc,width_percent,independent_floor desc,state,county,plan_id,code,role,pos) to ? (format parquet,compression zstd)",
                [str(path)],
            )
            summary[table] = hashfile(path)
        path = out / "summary.json"
        path.write_text(json.dumps(summary, indent=2) + "\n")
        print(
            path,
            hashfile(path),
            summary["all"],
            summary["prior"],
            summary["empty"],
            summary["leaders"][:3],
            summary["largest"][:3],
        )


if __name__ == "__main__":
    run()

"""Aggregate review only. State-limited registry taxonomy lacks street and billing proof."""

import json

import duckdb

from scripts.discovery_centene_geography import CONFIG, REG
from scripts.discovery_ed_streets import panels
from scripts.discovery_rates import require


def summary(db):
    db.execute("""
    create or replace temporary table reviewed as
    with versions as (
      select *,count(*) over(partition by npi) versions from registry
    ), roster as (
      select state,npi,plan_id,count(distinct (street,suite,postal,city)) locations,
             count(distinct (street,suite,postal,city,as_of,accepting)) variants
      from addr join members using(plan_set) semi join candidates using(state,npi,plan_id)
      group by all
    ), hospital as (
      select state,npi,plan_id,count(distinct ccn) hospitals from candidates group by all
    )
    select c.*, locations, variants, hospitals, versions,
      coalesce(r.kind='1' and c.state=r.state and c.postal=r.postal and upper(trim(c.city))=upper(trim(r.city)),false) locality,
      r.county is null missing_county, r.county=c.county same_county,
      list_contains(string_split(r.tax,' '),'207P00000X') emergency,
      regexp_matches(r.tax,'(^| )207P') family
    from candidates c join roster using(state,npi,plan_id)
    join hospital using(state,npi,plan_id) left join versions r using(npi)
    """)
    terms = {
        "all": "true",
        "missing": "versions is null",
        "multiple_records": "versions>1",
        "multi_address": "locations>1",
        "multiple_roster_versions": "variants>1",
        "multi_ccn": "hospitals>1",
        "emergency_family": "family",
        "emergency": "emergency",
        "local": "locality",
        "local_county_missing": "locality and missing_county",
        "local_county_disagrees": "locality and not same_county",
        "local_emergency": "locality and emergency and versions=1 and (same_county or missing_county)",
        "focused": "locality and emergency and same_county and versions=1 and hospitals=1 and variants=1",
    }
    return {
        tag: db.execute(f"""select state,count(distinct npi),count(distinct ccn),
    count(distinct (npi,ccn)),count(distinct (plan_id,county)) from reviewed where {condition} group by state order by state""").fetchall()
        for tag, condition in terms.items()
    }


def main():
    db = duckdb.connect(config=CONFIG)
    for st in panels(db):
        if st == "GA":
            db.execute("create temp table candidates as from clean")
        else:
            require(st == "OH", "Unexpected panel")
            db.execute("insert into candidates from clean")
            db.execute(
                "create temp table selected_roster as from addr semi join candidates using(state,npi)"
            )
            db.execute("create or replace view addr as from selected_roster")
    require(
        db.execute(
            "select state,count(distinct npi) from candidates group by state order by state"
        ).fetchall()
        == [("GA", 18), ("OH", 30)],
        "Candidate drift",
    )
    require(REG.stat().st_size == 99964299, "Registry size drift")
    db.execute(
        """create temp table registry as
    select npi,kind,state,county,postal,city,tax from read_parquet(?)
    semi join candidates using(npi) where state='GA' union all
    select npi,kind,state,county,postal,city,tax from read_parquet(?)
    semi join candidates using(npi) where state='OH'""",
        [str(REG), str(REG)],
    )
    print(json.dumps(summary(db), indent=2))


if __name__ == "__main__":
    main()

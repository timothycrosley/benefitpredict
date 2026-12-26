"""Reconcile gross PY27 service-key losses by prior route and evidence strength.

Count one service per common listing. A hold is not an invalid price verdict.
All inputs are frozen, local summaries. No provider data or prices are exported.
"""

import json
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_service_index import load
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests.benchmark_marketplace_policy_parity import (
    EXPORT,
    MANIFEST,
    PANEL,
    PANEL_SHA,
    REPORTS,
    SCORES,
    details,
    holds,
    verify,
)

REPORT = "policy-parity-evfb_djx"
PIN = "09d902bea5be166d9ad42d63f82cdfaf5452a5e6c3c19ac14724d7fb64bd9f09"
DEST = REPORTS / "national-coordination/integration"


def classify(state, plan, net, panels):
    if (state, net) in panels:
        panel = panels[state, net]
        if "disputed_identity_rows" in panel:
            return "Centene professional overlap"
        require("withheld_links" in panel, "Unexpected overlap class")
        if plan.startswith("33602TX"):
            return "BCBSTX overlap"
        return "Oscar overlap"
    if plan.startswith("58081GA"):
        return "Oscar GA conflicting billing"
    if plan.startswith(("19898FL", "19636LA")):
        return "Group only"
    if plan.startswith(("94529WI", "36194FL050")):
        return "Individual 00 vs group 01"
    require(plan.startswith(("36194FL", "32225MT", "52664OH")), "Unexpected hold")
    return "Nonstandard variant only"


def prepare(d):
    name, sha = list(SCORES.items())[-1]
    b = REPORTS / name
    files = details(b / "report.json", sha)["files"]
    exports = details(EXPORT / "manifest.json", MANIFEST)
    require(
        exports["service_index"]["baseline"] == files["services.parquet"],
        "Inconsistent pricing basis",
    )
    panels = {
        (k[:2], v["network"]): v
        for k, v in details(PANEL / "manifest.json", PANEL_SHA)[
            "overlap_review"
        ].items()
    }
    lost = [
        (st, c, p, n, classify(st, p, n, panels))
        for (st, c, p), (n, v) in holds().items()
        if v
    ]
    load(d, "held", "state county plan_id network reason", lost)
    for f, table in [
        ("measures", "prior"),
        ("services", "post"),
        ("before_services", "pre"),
        ("basket", "basket"),
    ]:
        f += ".parquet"
        d.read_parquet(verify(b / f, files[f])).create_view(table)
    for f, table, hashes in [
        ("services", "svc", exports["service_index"]["markets"]),
        ("coverage", "catalog", exports["coverage"]),
    ]:
        d.read_parquet(
            [
                verify(EXPORT / s / (f + ".parquet"), hashes[s])
                for s in sorted({r[0] for r in lost})
            ]
        ).create_view(table)
    q = d.execute
    q("""create table roster as
        select row_number() over()::int lid,state,county,plan_id,network,reason,
        left(plan_id,5) issuer,left(plan_id,10) product,p.carrier,
        p.local_services old_units,c.priced_services new_units
        from held join prior p using(state,county,plan_id,network)
        join catalog c using(state,county,plan_id)
        where not p.candidate and p.local_services>0""")
    q("""create table rates as
        select row_number() over()::int rid,state,county,network,code,category,negotiated,organizations,
          scoped,newest,undated
        from (from post where state not in (select state from pre) union all from pre)
        semi join roster using(state,county,network)
        join basket using(code)""")
    q("""create table retained as
        select lid,code from svc join roster using(state,county,plan_id,network)""")
    q("""create table missed as
       with m as (select lid,rid,code from roster join rates using(state,county,network))
       select lid,rid from m anti join retained using(lid,code)""")
    q("""create table severity as
       with m as (select lid,count(*) loss from missed group by all)
       select *,coalesce(loss,0) dropped from roster left join m using(lid)""")
    require(
        not q("""select lid from severity left join (select lid,count(*) n from retained group by all)
       using(lid) where new_units<>coalesce(n,0) or dropped>old_units or old_units-dropped>new_units limit 1""").fetchall(),
        "Service counts",
    )
    q("""create table traits as
        with support as (
         select state,network,code,count(distinct county) places from retained join roster using(lid) group by all
        )
        select r.rid,r.code,r.category,r.negotiated,r.organizations,r.scoped,r.newest,r.undated,
               coalesce(s.places,0) elsewhere
        from rates r left join support s using(state,network,code)""")


def read(d, sql):
    c = d.execute(sql)
    fields = [x[0] for x in c.description]
    return [dict(zip(fields, r, strict=True)) for r in c.fetchall()]


def summary(d, fields):
    return read(
        d,
        f"""with volume as (
        select {fields},count(*) previously_priced,count(distinct plan_id) plans,
               count(distinct county) counties,sum(old_units) previous,sum(new_units) surviving,
               countif(dropped>0) affected,countif(new_units=0) now_empty,
               countif(dropped*10>=old_units*9) lost_at_least_90pct,
               countif(dropped*2>=old_units) lost_at_least_half,
               round(median(dropped),1) median_lost,round(median(new_units),1) median_remaining,
               max(dropped) max_loss
        from severity group by all),
      losses as (select {fields},count(*) lost,
               countif(negotiated>0) negotiated,countif(negotiated>=3) three_negotiated,
               countif(organizations>=3) three_provider_ids,countif(scoped) scoped,
               countif(undated>0) includes_undated,countif(newest>=date '2026-12-01') latest_december,
               countif(elsewhere>0) same_code_survives_on_network,
               countif(new_units=0) in_now_empty
        from missed join roster using(lid) join traits using(rid) group by all)
        select *,round(100.0*lost/previous,2) lost_pct from volume join losses using({fields})
        order by lost desc,{fields}""",
    )


def opportunities(d, fields, top=False):
    group = "network," if top else ""
    extra = (
        "qualify row_number() over(partition by network order by lost desc,code)<=10"
        if top
        else ""
    )
    return read(
        d,
        f"""with t as (select {group}{fields},count(*) lost,
        countif(new_units=0) in_now_empty,countif(negotiated>0) negotiated,
        countif(negotiated>=3) three_negotiated,countif(elsewhere>0) surviving_on_network,
        countif(new_units=0 and negotiated>=3 and elsewhere>0) priority
        from missed join roster using(lid) join traits using(rid) group by all)
        from t {extra} order by lost desc,{group}{fields}""",
    )


def queue(d):
    d.execute("""create table review as
        with supporting as (
            select distinct state,network,county,code,true peer
            from retained join roster using(lid)
        )
        select lid,state,issuer,network,county,product,plan_id,code,coalesce(peer,false) peer
        from missed join roster using(lid) join traits using(rid)
        left join supporting using(state,network,county,code)
        where new_units=0 and negotiated>=3 and elsewhere>0""")
    count = read(
        d,
        """select count(*) keys_for_review,count(distinct lid) listings,
        count(distinct(state,network,county)) network_counties,countif(peer) same_county_keys,
        count(distinct lid) filter(peer) same_county_listings from review""",
    )[0]
    codes = read(
        d,
        """select state,issuer,network,code,count(*) listings,
        count(distinct county) counties,countif(peer) same_county,
        count(distinct plan_id) plans from review group by all
        order by listings desc,same_county desc,state,network,code""",
    )
    ranked = read(
        d,
        """select state,issuer,network,county,count(distinct lid) listings,count(*) lost_keys,
           countif(peer) same_county_keys,string_agg(distinct code,',' order by code) codes
        from review group by all order by listings desc,same_county_keys desc,lost_keys desc,state,network,county""",
    )
    return {"total": count, "by_code": codes, "by_county": ranked}


def run():
    with (
        reservation(5000000),
        duckdb.connect(
            config={
                "threads": 1,
                "memory_limit": "340MB",
                "max_temp_directory_size": "0GB",
                "preserve_insertion_order": False,
            }
        ) as d,
    ):
        check = details(DEST / REPORT / "paired.json", PIN)
        prepare(d)
        totals = read(
            d,
            """select count(*) pairs,sum(old_units) old_units,sum(new_units) new_units,sum(dropped) lost,countif(new_units=0) now_empty from severity""",
        )[0]
        expected = check["within_positive_release_holds"]["total"]
        require(
            list(totals.values())
            == [expected[k] for k in ("listings", "left", "right", "lost", "last")],
            "National totals",
        )
        result = {"basis": PIN, "candidate": MANIFEST, "totals": totals}
        for k, fields in {
            "classes": "reason",
            "issuer": "state,issuer,carrier",
            "network": "state,issuer,network,reason",
            "product": "state,product,network,reason",
        }.items():
            rows = summary(d, fields)
            require(
                sum(r["lost"] for r in rows) == expected["lost"], "Attribution error"
            )
            result[k] = rows
        result["categories"] = opportunities(d, "category")
        result["codes"] = opportunities(d, "category,code")
        result["largest_codes_by_network"] = opportunities(d, "category,code", True)
        result["priority_queue"] = queue(d)
        require(
            result["priority_queue"]["total"]["keys_for_review"]
            == sum(row["priority"] for row in result["codes"]),
            "Queue mismatch",
        )
        result["limits"] = [
            "Gross old-minus-new service keys for common exact HIOS and FIPS, PY27. Scope is the Dec25 256-code rescore before post-publication supplements.",
            "Units count code presence per listing. Product is the ten-character HIOS stem. This is not a count of underlying contracts or rates.",
            "Class explains the aggregate veto. Individual code validity and the specific reason no reviewed witness survived are unknown.",
            "Negotiated and provider counts are prior compact maxima per comparable role, basis and modifier. Provider IDs are not independent billing entities.",
            "Priority counts keys on now-empty listings with at least three historical negotiated provider IDs and the same code retained on this network in the affected sample. No transfer between locations.",
            "A listing can lose one code and gain a different one. Categories and codes overlap by listing. Summaries only include groups with losses.",
        ]
        out = (
            Path(tempfile.mkdtemp(prefix="lost-services-", dir=data_directory(DEST)))
            / "losses.json"
        )
        out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
        print(out, hashfile(out), totals)
        for r in result["classes"]:
            print(r["reason"], r["lost"], r["now_empty"])


if __name__ == "__main__":
    run()

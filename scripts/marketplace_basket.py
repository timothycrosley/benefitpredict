"""Measure local billing-unit availability for the national marketplace inventory."""

import argparse
import csv
import json
import tempfile
from pathlib import Path

import duckdb

from benefitpredict._inpatient import INPATIENT
from scripts.build_procedure_vocab import build_rows
from scripts.marketplace_continuity import INDEXES, continuity
from scripts.marketplace_product import SCOPE
from scripts.marketplace_scorecard import score
from scripts.national_breadth import STAGE, WORK, baseline
from scripts.national_levels import SOURCE
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

RUCC_URL = (
    "https://www.ers.usda.gov/media/5768/2023-rural-urban-continuum-codes.csv?v=58328"
)
RUCC = "ec455ee2a8bc5fc8e070575ea5bee7dce46fc6037f8c3449cbf56e8b45331fa7"
AS_OF = "2026-12-25"


def basket():
    result = []
    for row in build_rows():
        if row["cat"] in {"Medical equipment", "Gene therapy"} or row["id"].startswith(
            "medicare-"
        ):
            continue
        (code,) = row["codes"]
        result.append((code, row["id"], row["cat"], row["row"]))
    require(len(result) == len({r[0] for r in result}) == 256, "Review basket changes")
    return result


def geography(db):
    source = ROOT / "cache/national-coverage" / (RUCC + ".csv")
    require(hashfile(source) == RUCC, "USDA file changed")
    weights = json.loads(SOURCE.read_bytes())
    counties = []
    with source.open(encoding="latin1") as f:
        for r in csv.DictReader(f):
            if r["Attribute"] != "RUCC_2023" or r["State"] not in weights["selections"]:
                continue
            state, fips = r["State"], r["FIPS"]
            county = r["County_Name"].removesuffix(" County") if state == "WA" else fips
            counties.append(
                (
                    state,
                    county,
                    fips,
                    int(r["Value"]),
                    weights["population"].get(fips),
                    weights["selections"][state],
                )
            )
    db.execute("""create table geo(state varchar,county varchar,fips varchar,rucc int,
        population bigint,selections bigint,primary key(state,county))""")
    db.executemany("insert into geo values(?,?,?,?,?,?)", counties)
    return sum(weights["selections"].values())


def summarize(db, state, folder, supplement=False):
    """Count providers only within comparable billing units. Keep evidence types separate."""
    q = db.execute
    db.read_parquet(str(folder / "prices.parquet")).create_view("rates", replace=True)
    eligible = ""
    if state != "WA" and "sources" in db.table("rates").columns:
        eligible = (
            "where starts_with(code,'MS-DRG-') or not list_has_any(sources, $excluded)"
        )
    scope = "link='verified'" if state == "WA" else "scope='single network'"
    q(
        f"""insert into services
        with units as (
          select county,network,code,basis,role,modifier,
                 count(distinct provider_id) as organizations,
                 bool_or({scope}) as scoped,min(snapshot) as oldest,max(snapshot) as newest,
                 countif(snapshot is null) as undated
          from rates semi join basket using(code) {eligible}
          group by all
        )
        select $market,$extra,county,network,code,max(organizations),
          coalesce(max(organizations) filter(basis='negotiated'),0),
          bool_or(scoped),min(oldest),max(newest),sum(undated)
        from units group by county,network,code""",
        dict(
            market=state,
            extra=supplement,
            **({"excluded": sorted(INPATIENT)} if eligible else {}),
        ),
    )


def measures(db):
    db.execute("""create table measures as
        with coverage as (
            select state,county,network,count(*) as local_services,
                countif(organizations>=3) as comparable,
                countif(negotiated>0) as negotiated_services,
                countif(negotiated>=3) as negotiated_choice,
                countif(scoped) as scoped_services,
                min(oldest) as oldest,max(newest) as newest,sum(undated) as undated
            from services group by state,county,network
        ), choices as (
            select l.state,l.county,l.plan_id,l.carrier,l.status as original_status,
                   c.candidate,
                   if(c.candidate,coalesce(a.network,l.network),l.network) as network,
                   if(c.candidate,coalesce(a.evidence,l.route_evidence),l.route_evidence) as evidence,
                   g.fips,g.rucc,g.population,g.selections
            from baseline l left join geo g using(state,county)
            left join supplements a using(state,county,plan_id)
            cross join (values(false),(true)) c(candidate)
        ), weighted as (
            select *, population::double / count(*) over(partition by candidate,state,county) as share
            from choices
        )
        select w.*,share*selections/sum(share order by county,plan_id) over(partition by candidate,state) as weight,
               (select count(*) from basket) as denominator,
               coalesce(local_services,0) as local_services,coalesce(comparable,0) as comparable,
               coalesce(negotiated_services,0) as negotiated_services,
               coalesce(negotiated_choice,0) as negotiated_choice,
               coalesce(scoped_services,0) as scoped_services,
               oldest,newest,undated
        from weighted w left join coverage using(state,county,network)""")


def billing_overlay(db, billing, directory, markets, receipts, out):
    """Recompute changed networks for the candidate only. Freeze original release measures."""
    q = db.execute
    manifest = json.loads((billing / "manifest.json").read_bytes())
    evidence = json.loads((directory / "evidence.json").read_bytes())
    require(evidence["candidate"] == billing.name, "Directory mismatch")
    q("create table prior_measures as from measures")
    q("create table before_services as from services where false")
    q("create table new_local(state varchar,county varchar,plan_id varchar)")
    files = []
    for state, r in manifest.items():
        source = billing / state
        prior = markets[state]
        proof = json.loads((billing / "private" / state / "evidence.json").read_bytes())
        require(
            r["private"]
            and r["state"] == state
            and r["billing"]["source"] == proof["route"]["digest"]
            and hashfile(prior / "snapshot.json") == proof["prior"],
            "Billing cohort",
        )
        for name, sha in r["sha256"].items():
            require(hashfile(source / name) == sha, "Billing candidate drift")
        require(
            r["sha256"]["plans.parquet"] == receipts[state]["sha256"]["plans.parquet"],
            "Plan drift",
        )
        q(
            """insert into new_local select ?,county,plan_id from read_parquet(?) p
           semi join read_parquet(?) a using(county,network)
           anti join read_parquet(?) b using(county,network) where year=2027""",
            [
                state,
                str(source / "plans.parquet"),
                str(source / "prices.parquet"),
                str(prior / "prices.parquet"),
            ],
        )
        q("insert into before_services from services where state=?", [state])
        q("delete from services where state=?", [state])
        summarize(db, state, source)
        q(
            """update services set supplement=true where state=? and network in
                    (select network from supplements where state=?)""",
            [state, state],
        )
        receipts[state] = r
        if state in evidence["states"]:
            path = directory / (state + ".parquet")
            require(
                hashfile(path) == evidence["states"][state]["sha256"],
                "Directory units drift",
            )
            files.append(str(path))
    q("drop table measures")
    measures(db)
    q("delete from measures where not candidate")
    q("insert into measures from prior_measures where not candidate")
    q("""create temp table delta as select a.state,a.county,a.plan_id,a.network,
        a.local_services-b.local_services as services,a.comparable-b.comparable as choices,b.local_services as previous
        from measures a join prior_measures b using(candidate,state,county,plan_id) where a.candidate""")
    require(
        not q("from delta where services<0 or choices<0 limit 1").fetchall(),
        "Lost services",
    )
    require(
        not q("""from measures a join prior_measures b using(candidate,state,county,plan_id)
        where a.negotiated_services!=b.negotiated_services or a.negotiated_choice!=b.negotiated_choice
        limit 1""").fetchall(),
        "A fee schedule changed negotiated coverage",
    )
    q(
        """create table directory_units as select substring(plan_id,6,2) as state,county,plan_id,network,code,
          role,modifier,basis,count(distinct provider_id) as groups_local,count(distinct npi) as clinicians,
          min(last_updated_on) as earliest,max(last_updated_on) as latest
          from read_parquet(?) semi join basket using(code) group by all""",
        [files],
    )
    require(
        not q(
            """from directory_units anti join services using(state,network,county,code) limit 1"""
        ).fetchall(),
        "Orphan service",
    )
    require(
        not q("""from directory_units anti join (from measures where candidate and evidence='exact')
        using(state,network,county,plan_id) limit 1""").fetchall(),
        "Orphan directory plan",
    )
    q("""create table with_evidence as select m.*,d.verified_services,d.verified_choice from measures m
         left join (select state,county,plan_id,true as candidate,count(*) verified_services,countif(groups_local>=3) verified_choice
         from (select state,county,plan_id,code,max(groups_local) groups_local from directory_units group by all)
         group by state,county,plan_id) d using(state,county,plan_id,candidate)""")
    q("drop table measures")
    q("alter table with_evidence rename to measures")
    require(
        not q(
            "from measures where verified_services>local_services or verified_choice>comparable limit 1"
        ).fetchall(),
        "Excess corroboration",
    )
    for table in ("directory_units", "delta", "before_services", "new_local"):
        q(
            "copy " + table + " to ? (compression zstd)",
            [str(out / (table + ".parquet"))],
        )
    result = q("""select state,sum(services) services_added,sum(choices) choices_added,
      countif(services>0) improved,countif(previous=0 and services>0) first_service
      from delta group by state having sum(services)>0 order by state""")
    review = [
        dict(zip([c[0] for c in result.description], r)) for r in result.fetchall()
    ]
    print("Billing gains", review, flush=True)
    return {
        "candidate": billing.name,
        "directory": directory.name,
        "gains": review,
        "added_local": q("select count(*) from new_local").fetchall()[0][0],
        "corroborated": q("select sum(verified_services) from measures").fetchall()[0][
            0
        ],
    }


def run(
    inventory, folders, combined=None, ny_exchange=None, billing=None, directory=None
):
    require(
        bool(billing) == bool(directory) and (not billing or combined), "Billing inputs"
    )
    require(not ny_exchange or combined, "NY supplement requires prior candidate")
    with (
        reservation(8_000_000_000) as root,
        duckdb.connect(
            config={
                "threads": 6,
                "memory_limit": "12GB",
                "max_temp_directory_size": "0GB",
            }
        ) as db,
    ):
        q = db.execute
        checked = score(db, inventory, folders)
        total = geography(db)
        out = data_directory(
            tempfile.mkdtemp(prefix="basket-", dir=data_directory(root / "reports"))
        )
        print(out, flush=True)
        q(
            "create table basket(code varchar primary key,service varchar unique,category varchar,benefit varchar)"
        )
        db.executemany("insert into basket values(?,?,?,?)", basket())
        q("""create table services(state varchar,supplement boolean,county varchar,network varchar,
            code varchar,organizations int,negotiated int,scoped boolean,oldest date,newest date,undated bigint)""")
        q("""create table supplements(state varchar,county varchar,plan_id varchar,network varchar,
             evidence varchar,primary key(state,county,plan_id))""")
        markets = {s: STAGE / s for s in baseline()["states"]}
        markets["WA"] = WORK / "published-WA"
        if combined:
            receipts = json.loads((combined / "manifest.json").read_bytes())
            for state, receipt in receipts.items():
                require(receipt["private"] and state in markets, "Invalid candidate")
                for name, digest in receipt["sha256"].items():
                    require(
                        hashfile(combined / state / name) == digest,
                        "Candidate file drift",
                    )
                markets[state] = combined / state
            if ny_exchange:
                audit = json.loads((ny_exchange / "private/audit.json").read_bytes())
                require(audit["prior"] == combined.name, "Prior candidate mismatch")
                updated = json.loads((ny_exchange / "NY/snapshot.json").read_bytes())
                require(
                    updated["private"] and updated["state"] == "NY",
                    "Unexpected NY release",
                )
                for name, sha in updated["sha256"].items():
                    require(hashfile(ny_exchange / "NY" / name) == sha, "NY file drift")
                markets["NY"] = ny_exchange / "NY"
                receipts["NY"] = updated
            q("delete from additions")
            if ny_exchange:
                q(
                    """insert into supplements select 'NY',county,plan_id,network,evidence
                    from read_parquet(?) p semi join (from read_parquet(?) where year=2027 and network is null)
                    using(county,plan_id)
                    where p.year=2027 and starts_with(p.plan_id,'78124NY') and p.evidence='inferred product match'""",
                    [
                        str(markets["NY"] / "plans.parquet"),
                        str(combined / "NY/plans.parquet"),
                    ],
                )
                q(
                    """insert into additions select state,county,plan_id from supplements
                   semi join (select distinct county,network from read_parquet(?)) using(county,network)""",
                    [str(markets["NY"] / "prices.parquet")],
                )
                require(
                    q("select count(*) from additions").fetchall()[0]
                    == (updated["counts"]["new_offerings"],),
                    "NY coverage drift",
                )
        for state, folder in sorted(markets.items()):
            summarize(db, state, folder)
        for folder in folders:
            state = json.loads((folder / "manifest.json").read_bytes())["state"]
            q(
                """insert into supplements select ?,county,plan_id,network,evidence
                from read_parquet(?)""",
                [state, str(folder / "plans.parquet")],
            )
            if combined:
                q(
                    """insert into additions select ?,county,plan_id from read_parquet(?)
                    semi join (select distinct county,network from read_parquet(?)) using(county,network)""",
                    [
                        state,
                        str(folder / "plans.parquet"),
                        str(markets[state] / "prices.parquet"),
                    ],
                )
                q(
                    """update services set supplement=true where state=? and network in
                    (select network from supplements where state=?)""",
                    [state, state],
                )
            else:
                summarize(db, state, folder, True)
        require(
            not q("""select 1 from services group by state,county,network,code
              having count(*)>1 limit 1""").fetchone(),
            "Conflicting network-service records",
        )
        require(
            not q("""from services where supplement and scoped limit 1""").fetchone(),
            SCOPE,
        )
        links = continuity(db)
        q(
            "insert into supplements select state,county,plan_id,network,evidence from continuity"
        )
        q("insert into additions select state,county,plan_id from continuity")
        counts = q("""select count(*),count(distinct (b.state,b.plan_id))
            from baseline b left join additions a using(state,county,plan_id)
            where status='priced' or a.plan_id is not null""").fetchone()
        print("Continuity", links, "Combined", counts, flush=True)
        measures(db)
        overlay = None
        if billing:
            overlay = billing_overlay(db, billing, directory, markets, receipts, out)
            counts = q("""select count(*),count(distinct (state,plan_id)) from baseline b
                left join (from additions union from new_local) a using(state,county,plan_id)
                where status='priced' or a.plan_id is not null""").fetchall()[0]
            print("Updated", counts, flush=True)
        if combined:
            require(
                set(receipts) == {row[0] for row in links} | set(checked["markets"]),
                "Candidate markets",
            )
            for state in receipts:
                require(
                    not q(
                        """(select county,plan_id,network,evidence from measures
                    where candidate and state=? except all select county,plan_id,network,evidence
                    from read_parquet(?) where year=2027) limit 1""",
                        [state, str(markets[state] / "plans.parquet")],
                    ).fetchone(),
                    "Integrated plan mismatch",
                )
            require(
                not q("""from measures a join measures b using(state,county,plan_id)
                where a.candidate and not b.candidate and (a.local_services<b.local_services
                  or a.negotiated_choice<b.negotiated_choice) limit 1""").fetchone(),
                "Regression",
            )
        q("""create table priority as
            select state,carrier,network,evidence,count(*) as offerings,
                count(distinct plan_id) as plans,round(sum(weight),1) as proxy_selections,
                round(sum(weight*(denominator-local_services)/denominator),1) as weighted_gap,
                round(avg(local_services),1) as mean_services,
                round(avg(negotiated_choice),1) as mean_comparable
            from measures where candidate and local_services*5<denominator*4
            group by all order by weighted_gap desc,state,carrier,network""")
        q("copy priority to ? (header)", [str(out / "priority.csv")])
        require(
            q("select count(*) from measures").fetchone()
            == (2 * checked["offerings"],),
            "Listing drift",
        )
        require(
            not q(
                "from measures where weight is null or rucc not between 1 and 9 limit 1"
            ).fetchone(),
            "Missing county geography",
        )
        require(
            not q("from services where newest>? limit 1", [AS_OF]).fetchone(),
            "Future evidence",
        )
        for table in ("basket", "services", "measures", "continuity"):
            q(
                f"copy {table} to ? (format parquet,compression zstd)",
                [str(out / (table + ".parquet"))],
            )
        results = q(
            """select candidate,case when grouping(rucc<=3)=1 then 'all'
               when rucc<=3 then 'metro' else 'nonmetro' end as area,
               count(*) as listings,round(avg(local_services/denominator)*100,2) as mean_pct,
               round(avg(negotiated_choice/denominator)*100,2) as three_negotiated_pct,
               countif(local_services*5>=denominator*4) as hit_target,
               round(sum(weight),1) as proxy_total,
               round(sum(if(local_services*5>=denominator*4,weight,0)),1) as proxy_target,
               round(100*sum(if(local_services*5>=denominator*4,weight,0))/?,3) as national_proxy_pct
               from measures group by grouping sets ((candidate,rucc<=3),(candidate))
               order by 1,2""",
            [total],
        )
        summary = [
            dict(zip([c[0] for c in results.description], r))
            for r in results.fetchall()
        ]
        report = {
            "as_of": AS_OF,
            "national_selections": total,
            "usda": RUCC_URL,
            "pre_merge_supplements": checked,
            "integrated": receipts if combined else None,
            "continuity": links,
            "indexes": INDEXES,
            "combined_offerings": counts[0],
            "combined_plans": counts[1],
            "billing": overlay,
            "summary": summary,
            "files": {p.name: hashfile(p) for p in out.iterdir()},
        }
        (out / "report.json").write_text(json.dumps(report, indent=2))
        print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--combined", type=Path)
    parser.add_argument("--ny-exchange", type=Path)
    parser.add_argument("--billing", type=Path)
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    run(**vars(args))

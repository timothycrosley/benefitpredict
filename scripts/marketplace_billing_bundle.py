"""Local-only, additive professional fee schedules from typed NPI rosters."""

import argparse
import json
import shutil
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path

import duckdb

from scripts.broad_release import ORDER, scanner
from scripts.marketplace_billing import DAY, MARKETS, READER, codes, medical_route, read
from scripts.national_prices import calculate
from scripts.national_registry import REG
from scripts.national_release import hashfile, practice_labels
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation


def roster(db, state):
    # The rendering NPI and the organization's billing NPI must be in this
    # same disclosure group and registered in the same county. Require at
    # least one local clinician at the billing ZIP, keeping the whole county
    # roster for the Washington specialty denominator.
    db.execute(
        """create temp table members as
        with local as (
         select distinct p.provider_group_id,p.npi,p.tin,upper(trim(b.organization)) practice,
            b.county,b.postal as billing_zip,a.postal as clinician_zip,upper(trim(a.city)) city
         from disclosed p join registry a using(npi)
         join registry b on p.tin=b.npi and a.county=b.county
         where p.tin_type='npi' and p.business_name='' and b.kind='2' and a.kind='1'
           and a.state=? and b.state=? and b.county is not null and length(trim(b.organization))>2
           and regexp_full_match(b.postal,'[0-9]{5}') and regexp_full_match(p.tin,'1[0-9]{9}')
           and regexp_full_match(p.npi,'1[0-9]{9}')
        )
        select * from local qualify bool_or(billing_zip=clinician_zip)
              over(partition by provider_group_id,tin,county)""",
        [state, state],
    )


def prepare(db, state, source, tmp, *, linked_only=False):
    q = db.execute
    for table, name in [
        ("providers", "all_disclosed" if linked_only else "disclosed"),
        ("rates", "terms"),
        ("rate_providers", "refs"),
    ]:
        db.read_parquet(str(source / (table + ".parquet"))).create_view(name)
    if linked_only:
        q(
            "create temp table disclosed as from all_disclosed semi join refs using(provider_group_id)"
        )
    q(
        "create temp table registry as from read_parquet(?) where state=? and county is not null",
        [str(REG / "registry.parquet"), state],
    )
    roster(db, state)
    q("""create temp table unresolved as select distinct rate_group_id from refs
          anti join disclosed using(provider_group_id)""")
    # Never propagate part of a rate block with a missing group or an
    # alternative payment basis.
    q("""create temp table approved as select rate_group_id from terms anti join unresolved using(rate_group_id)
        group by 1 having bool_and(coalesce(negotiation_arrangement='ffs' and setting in ('outpatient','both')
        and negotiated_type='fee schedule' and billing_class='professional'
        and isfinite(negotiated_rate) and negotiated_rate>=0.20 and try_cast(expiration_date as date)>=date '2026-12-25'
        and regexp_full_match(expiration_date,'[0-9]{4}-[0-9]{2}-[0-9]{2}'),false))""")
    for name, select in [
        ("rates", "from terms semi join approved using(rate_group_id)"),
        ("rate_providers", "from refs semi join approved using(rate_group_id)"),
        (
            "providers",
            "select distinct provider_group_id,practice as business_name,tin,npi from members",
        ),
    ]:
        q(
            "copy (" + select + ") to ? (format parquet,compression zstd)",
            [str(tmp / (name + ".parquet"))],
        )
    calculate(db, state, tmp, tmp / "units.parquet", False, codes=codes())
    q(
        """create temp table raw as select * from read_parquet(?) semi join routes using(county)""",
        [str(tmp / "units.parquet")],
    )
    return q("""select (select count(*) from unresolved),count(distinct tin),count(distinct npi)
        from members""").fetchall()[0]


def supplement(db, route, work):
    q = db.execute
    scan = scanner()
    q("update raw set role='speech-care' where role='speech'")
    allowed = set(codes())
    for code, role in q("select distinct code,role from raw").fetchall():
        require(code in allowed, "Unexpected code")
        scan.string(role)
    practice_labels(db, scan)
    # A display label cannot resolve a collision with a prior provider ID.
    # Skip these names, as well as multiple legal names with one label.
    q("""create temp table clean as with usable as (
        select distinct county,org,provider,city from raw join names using(practice)
        where regexp_matches(city,'[A-Za-z]') and not regexp_matches(city,'[0-9@]')
        and not regexp_matches(lower(provider),'veterans|vamc')
    ) select * from usable anti join original_providers using(county,provider)
    qualify count(*) over(partition by county,provider)=1""")
    for (city,) in q("select distinct city from clean").fetchall():
        scan.string(city)
    q("""create temp table kept as select county,org,provider,city,code,role,modifier,basis,cents
        from raw join clean using(county,org,city)
        window w as (partition by code,role,modifier,basis)
        qualify cents between median(cents) over w/5 and median(cents) over w*3""")
    q("""create temp table directory as
      select county,org,provider,city,(coalesce(high,-1)+row_number() over(partition by county order by org))::integer provider_id
      from (select distinct county,org,provider,city from kept)
      left join (select county,max(provider_id) high from original_providers group by county) using(county)""")
    require(
        not q(
            "select 1 from directory group by county,org having count(*)>1 limit 1"
        ).fetchall(),
        "Ambiguous practice",
    )
    q(
        """create temp table additions as select code,network,county,provider_id,basis,role,modifier,
      [cents] as cents,?::date as snapshot,'provider scope unverified' as scope,[?] as sources
      from kept join directory using(county,org,provider,city) join routes using(county)""",
        [DAY, route["digest"]],
    )
    require(
        not q("""select 1 from additions group by code,network,county,provider_id,basis,role,modifier
        having count(*)>1 limit 1""").fetchall(),
        "Duplicate unit",
    )
    # Private provider provenance stays outside the state bundle.
    q(
        """copy (select county,provider_id,list(distinct tin order by tin) billing_npis,
        list(distinct npi order by npi) roster_npis from directory d join members m using(county)
        where d.org='n'||m.practice group by all order by county,provider_id)
        to ? (compression zstd)""",
        [str(work / "roster.parquet")],
    )
    q(
        "copy (from additions order by " + ORDER + ") to ? (compression zstd)",
        [str(work / "added.parquet")],
    )


def build(job):
    prior, out, state = job
    route = medical_route(state)
    src = prior / state
    dest = data_directory(out / state)
    work = data_directory(out / "private" / state)
    folder = ROOT / "normalized/national-coverage/billing" / hashfile(READER)
    read((folder, route))
    meta = json.loads((src / "snapshot.json").read_bytes())
    for name, sha in meta["sha256"].items():
        require(hashfile(src / name) == sha, "Prior bundle changed")
    with (
        tempfile.TemporaryDirectory(dir=work) as tmp,
        duckdb.connect(
            config={
                "threads": 3,
                "memory_limit": "10GB",
                "temp_directory": tmp,
                "max_temp_directory_size": "6GB",
            }
        ) as db,
    ):
        q = db.execute
        for table in ("plans", "providers", "prices"):
            db.read_parquet(str(src / (table + ".parquet"))).create_view(
                "original_" + table
            )
        q(
            """create temp table routes as with known as (
          select distinct network from original_prices where sources=[?])
          select distinct county,network from original_plans semi join known using(network)
          qualify bool_and(coalesce(plan_id in (from unnest(?)) and evidence in ('exact','exact disclosure ID, inferred network continuity'),false))
          over(partition by network)""",
            [route["digest"], route["plans"]],
        )
        require(q("select count(*) from routes").fetchall()[0][0] > 0, "Missing routes")
        stats = prepare(db, state, folder / route["digest"], Path(tmp))
        supplement(db, route, work)
        n, pr, codes_added, counties = (
            q("""select count(*),count(distinct (county,provider_id)),
          count(distinct code),count(distinct county) from additions""").fetchall()[0]
        )
        print(state, stats, n, pr, codes_added, counties, flush=True)
        require(n and pr, "No usable professional units")
        for name in ("plans.parquet", "catalog.parquet", "counties.json"):
            shutil.copyfile(src / name, dest / name)
            require(hashfile(dest / name) == meta["sha256"][name], "Catalog drift")
        q(
            """copy (from original_providers union all select county,provider_id,provider,city from directory
            order by county,provider_id) to ? (compression zstd)""",
            [str(dest / "providers.parquet")],
        )
        q("set threads=1")
        q(
            "copy (from original_prices union all from additions order by "
            + ORDER
            + ") to ? (compression zstd)",
            [str(dest / "prices.parquet")],
        )
        for table in ("providers", "prices"):
            db.read_parquet(str(dest / (table + ".parquet"))).create_view(
                "final_" + table
            )
        require(
            not q(
                "from final_prices anti join final_providers using(county,provider_id) limit 1"
            ).fetchall(),
            "Unlinked price",
        )
        require(
            not q(
                "select 1 from final_providers group by county,provider_id having count(*)>1 limit 1"
            ).fetchall(),
            "Reused ID",
        )
        q("set threads=3")
        for lo, hi in zip(range(0, 100, 5), range(5, 105, 5)):
            a, b = f"{lo:02}", f"{hi:02}" if hi < 100 else "ZZ"
            require(
                not q(
                    """(from original_prices where code>=? and code<? union all from additions where code>=? and code<?)
                except all from final_prices where code>=? and code<? limit 1""",
                    [a, b] * 3,
                ).fetchall(),
                "Price drift",
            )
        counts = dict(meta["counts"])
        counts["prices"], counts["codes"], counts["counties"] = q(
            "select count(*),count(distinct code),count(distinct county) from final_prices"
        ).fetchall()[0]
        counts["providers"] = q("select count(*) from final_providers").fetchall()[0][0]
        require(
            counts["prices"] == meta["counts"]["prices"] + n
            and counts["providers"] == meta["counts"]["providers"] + pr,
            "Count drift",
        )
        receipt = {
            "state": state,
            "private": True,
            "counts": counts,
            "billing": {
                "added": n,
                "providers": pr,
                "codes": codes_added,
                "counties": counties,
                "source": route["digest"],
                "held_blocks": stats[0],
            },
            "sha256": {f.name: hashfile(f) for f in dest.iterdir()},
        }
        (dest / "snapshot.json").write_text(json.dumps(receipt, indent=2))
        (work / "evidence.json").write_text(
            json.dumps(
                {
                    "route": route,
                    "prior": hashfile(src / "snapshot.json"),
                    "files": {
                        f.name: hashfile(f) for f in work.iterdir() if f.is_file()
                    },
                },
                indent=2,
            )
        )
        return state, receipt


def _exact_offerings(db, route):
    """Replay the exact plan, disclosure and network join against this inventory."""
    state, digest = route["state"], route["digest"]
    network, label = route["network_id"], route["network"]
    require(
        network
        and label
        and route["networks"] == [label]
        and route["filter_network"] is False,
        "Require a single unfiltered network",
    )
    rows = db.execute(
        """select distinct o.county,o.plan,o.network,o.name
           from evidence e join offering o using(plan)
           join asset a using(sha)
           where e.sha=? and e.basis='exact' and o.state=? and o.basis='exact'
             and a.path=? and exists(select 1 from source where sha=e.sha and url=?)
           order by 2,1""",
        (digest, state, route["source_path"], route["source"]),
    ).fetchall()
    if {r[1] for r in rows} != set(route["plans"]) or {(r[2], r[3]) for r in rows} != {
        (network, label)
    }:
        return []
    return [(county, plan, key) for county, plan, key, _ in rows]


# Assigned codes only. Never treat CSTM-00, blanks, mixed/invalid tokens or
# unassigned numeric values as proof of a disjoint location.
# https://www.cms.gov/medicare/coding-billing/place-of-service-codes/code-sets
_POS = r"(?:0[1-9]|1[0-9]|2[0-7]|3[1-4]|4[129]|5[0-8]|6[01256]|7[12]|81|99)"
_POS_LIST = _POS + "(," + _POS + ")*"


def _office_scope(conn, basket_codes):
    """Keep uncertain prices as vetoes, separate explicit non-office siblings.

    This is a private worklist only. The normalized reader does not retain
    additional_information, and some settings are absent upstream. Revisit
    every proposed lead against the complete original before any admission.
    """
    conn.execute(
        """create temp table office_scope as
        select t.*,case
          when billing_class='institutional' then 'institutional'
          when regexp_full_match(modifiers,'(24|25|26|TC|Q6|GC|95|GT|59|50|LT|RT)(,(24|25|26|TC|Q6|GC|95|GT|59|50|LT|RT))*')
            then 'modified'
          when billing_class='professional' and regexp_full_match(service_codes,?)
            and not list_contains(string_split(service_codes,','),'11') then 'other_pos'
          when billing_class is distinct from 'professional' or modifiers is distinct from ''
            or not coalesce(regexp_full_match(service_codes,?),false) then 'unknown_scope'
          when t.negotiation_arrangement='ffs' and t.setting in ('outpatient','both')
            and t.negotiated_type in ('fee schedule','negotiated')
            and isfinite(t.negotiated_rate) and t.negotiated_rate>=0.20
            and abs(round(t.negotiated_rate*100)-t.negotiated_rate*100)<0.000001
            and try_cast(t.expiration_date as date)>=current_date
            and regexp_full_match(t.expiration_date,'[0-9]{4}-[0-9]{2}-[0-9]{2}')
            and t.billing_code_type in ('CPT','HCPCS') then 'office'
          else 'unsupported_terms' end as office_status
        from terms t where t.billing_code in (from unnest(?))""",
        [_POS_LIST, _POS_LIST, basket_codes],
    )


def _office_leads(conn, sub, state, network, offerings, services, basket_codes, output):
    """Project leads only. Raw conditions and plan participation still need review."""
    q = conn.execute
    for table, name in [
        ("providers", "disclosed"),
        ("rates", "terms"),
        ("rate_providers", "refs"),
    ]:
        conn.read_parquet(str(sub / (table + ".parquet"))).create_view(name)
    q(
        """create temp table registry as from read_parquet(?)
         where state=? and county is not null""",
        [str(REG / "registry.parquet"), state],
    )
    roster(conn, state)
    q("""create temp table unresolved as select distinct rate_group_id from refs
         anti join disclosed using(provider_group_id)""")
    # Compare across every biller and clinician before local roster filtering.
    _office_scope(conn, basket_codes)
    q("""create temp table peers as
        select distinct p.provider_group_id,p.tin,p.npi,p.tin_type,
          t.billing_code as code,t.negotiated_type as basis,t.negotiated_rate as amount,
          u.rate_group_id is null and t.office_status='office' as eligible
        from office_scope t join refs r using(rate_group_id)
        join disclosed p using(provider_group_id) left join unresolved u using(rate_group_id)
        where t.office_status not in ('institutional','modified','other_pos')""")
    q(
        """create temp table candidates as
        with bill as (select tin,code from peers group by 1,2
            having bool_and(eligible) and count(distinct (amount,basis,tin_type))=1),
        clinician as (select npi,code from peers group by 1,2
            having bool_and(eligible) and count(distinct (amount,basis,tin,tin_type))=1)
        select ? as network,m.county,p.code,p.basis,count(distinct p.tin) as practices
        from peers p semi join bill using(tin,code) semi join clinician using(npi,code)
        join members m using(provider_group_id,npi,tin)
        where p.tin_type='npi' and m.billing_zip=m.clinician_zip
        group by all""",
        [network],
    )
    q("create temp table exact_offers(county varchar, plan varchar, network varchar)")
    conn.executemany("insert into exact_offers values(?,?,?)", offerings)
    q(
        """copy (select ? as state,county,plan,network,code,basis,practices
         from exact_offers join candidates using(county,network)
         anti join (select county,network,code from read_parquet(?) where state=?)
         using(county,network,code)
         order by county,plan,code,basis) to ? (format parquet, compression zstd)""",
        [state, str(services), state, str(output)],
    )
    return q(
        "select count(distinct (county,plan,code)) from read_parquet(?)", [str(output)]
    ).fetchall()[0][0]


def reconcile_batch(batch_dir, db, score_dir=None, states=None):
    """Create a new isolated research report. Never write coverage or mutate the inventory."""
    from scripts.marketplace_basket import basket
    from scripts.marketplace_billing import QUEUE_VERSION, validate_batch_audit

    batch_path = Path(batch_dir).absolute()
    allowed_states = {s.upper() for s in states} if states else None
    basket_codes = sorted(
        {r[0] for r in basket() if len(r[0]) == 5 and not r[0].startswith("D")}
    )
    with reservation(12_000_000_000) as root, ExitStack() as stack:
        if not isinstance(db, sqlite3.Connection):
            db_path = Path(db).absolute()
            require(
                db_path.resolve(strict=True) == db_path and root in db_path.parents,
                "Expected private inventory on the data volume",
            )
            db = stack.enter_context(
                closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True))
            )
            db.execute("pragma temp_store=memory")
            db.execute("begin")
        require(
            batch_path.parent
            == root / "normalized/national-coverage/billing-batch" / f"v{QUEUE_VERSION}"
            and batch_path.name == hashfile(READER)
            and batch_path.is_dir(),
            "Unexpected batch",
        )
        data_directory(batch_path)
        if score_dir is None:
            score_dir = db.execute(
                "select version from imported where name='score'"
            ).fetchone()[0]
        services = Path(score_dir) / "services.parquet"
        require(services.is_file(), "Missing baseline services")
        out = Path(
            tempfile.mkdtemp(
                prefix="billing-leads-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        summary = []
        output_bytes = 0
        for sub in sorted(batch_path.iterdir()):
            if not sub.is_dir():
                continue
            entry = {"digest": sub.name, "status": "held", "lead_units": 0}
            try:
                require(not sub.is_symlink(), "Unexpected batch link")
                audit_file = sub / "audit.json"
                require(
                    audit_file.is_file() and not audit_file.is_symlink(),
                    "Missing batch audit",
                )
                audit = json.loads(audit_file.read_bytes())
                route = audit["route"]
                state = route["state"]
                if allowed_states and state not in allowed_states:
                    continue
                validate_batch_audit(sub, audit)
                entry.update(state=state, audit_sha=hashfile(audit_file))
                offerings = _exact_offerings(db, route)
                require(offerings, "Missing or changed exact network and plan evidence")
                target = out / (sub.name + ".parquet")
                with (
                    tempfile.TemporaryDirectory(dir=out) as tmp,
                    duckdb.connect(
                        config={
                            "threads": 3,
                            "memory_limit": "4GB",
                            "temp_directory": tmp,
                            "max_temp_directory_size": "4GB",
                        }
                    ) as conn,
                ):
                    part = Path(tmp) / "leads.parquet"
                    n = _office_leads(
                        conn,
                        sub,
                        state,
                        route["network_id"],
                        offerings,
                        services,
                        basket_codes,
                        part,
                    )
                    entry["scope_rows"] = dict(
                        conn.execute(
                            "select office_status,count(*) from office_scope group by 1 order by 1"
                        ).fetchall()
                    )
                    entry["unresolved_rate_groups"] = conn.execute(
                        "select count(*) from unresolved"
                    ).fetchall()[0][0]
                    output_bytes += part.stat().st_size
                    if output_bytes > 6_000_000_000:
                        raise RuntimeError("Batch report exceeds storage budget")
                    digest = hashfile(part)
                    part.rename(target)
                entry.update(status="review_required", lead_units=n, leads_sha=digest)
            except (
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                OSError,
                duckdb.Error,
            ) as exc:
                entry["reason"] = str(exc)[:256]
            summary.append(entry)
        report = {
            "directory": str(out),
            "score": str(score_dir),
            "batch": str(batch_path),
            "private": True,
            "verified_gains": 0,
            "sources": summary,
        }
        part = out / "report.part"
        part.write_text(json.dumps(report, indent=2))
        part.rename(out / "report.json")
        return report


def run(prior):
    with reservation(42_000_000_000) as root:
        out = Path(
            tempfile.mkdtemp(
                prefix="billing-",
                dir=data_directory(root / "staging/national-coverage"),
            )
        )
        print(out, flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = dict(pool.map(build, [(prior, out, s) for s in MARKETS]))
        (out / "manifest.json").write_text(json.dumps(results, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", nargs="?", type=Path)
    parser.add_argument("--from-batch", type=Path)
    parser.add_argument("--inventory-db", type=Path)
    parser.add_argument("--state", action="append", dest="states")
    args = parser.parse_args()
    if args.from_batch:
        from scripts.marketplace_discovery import DEST

        db_path = args.inventory_db or (DEST / "inventory.sqlite")
        summary = reconcile_batch(args.from_batch, db_path, states=args.states)
        print(json.dumps(summary, indent=2), flush=True)
    elif args.prior:
        run(args.prior)
    else:
        parser.error("Provide either prior bundle path or --from-batch")


if __name__ == "__main__":
    main()

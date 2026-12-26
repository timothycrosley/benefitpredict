"""Screen inherited hospital links for legal-name conflicts. No automatic admissions."""

import json
import sys
from pathlib import Path

import duckdb

from scripts.marketplace_workers import admissions
from scripts.national_release import hashfile


def screen(db, links):
    paths = list(admissions())
    files = json.loads((links / "audit.json").read_bytes())["files"]
    for name in ("offerings", "facilities"):
        p = links / (name + ".parquet")
        if hashfile(p) != files[p.name]:
            raise ValueError("Changed hospital links")
        db.read_parquet(str(p)).create_view(name)
    for name in ("providers", "rate_providers", "rates"):
        parts = []
        for item in paths:
            p = item["folder"] / (name + ".parquet")
            if hashfile(p) != item["hashes"][p.name]:
                raise ValueError("Changed admission data")
            parts.append(str(p))
        db.read_parquet(parts, filename=True).create_view("raw_" + name)
        db.execute(f"""create view {name} as select * exclude(filename),
            split_part(filename,'/',-2) sha from raw_{name}""")
    db.execute(
        """create macro normalized(s) as regexp_replace(upper(s),'[^A-Z0-9]','','g')"""
    )
    db.execute("""create temp table reviewed as
        with sites as (select state,county,sha,route,code,cents,tin,organization,unnest(npis) npi
          from facilities),
        groups_checked as (select *,count(*) over(partition by sha,provider_group_id) members,
          count(distinct normalized(business_name)) over(partition by sha,npi) names
          from providers)
        select s.*,p.provider_group_id,p.business_name,p.members,p.names,
          coalesce(normalized(organization)=normalized(business_name) and
            length(normalized(business_name))>2,false) exact_name
        from sites s join groups_checked p using(sha,npi,tin)
        join rate_providers l using(sha,provider_group_id)
        join rates r using(sha,rate_group_id)
        where billing_code_type='MS-DRG' and code='MS-DRG-'||right(billing_code,3)
        and round(negotiated_rate*100)=cents and setting='inpatient'
        and billing_class='institutional' and negotiated_type='negotiated'
        and negotiation_arrangement='ffs' and modifiers='' and service_codes=''
        and try_cast(expiration_date as date)>=date '2026-12-25'""")
    db.execute("""create temp table impact as select o.state,o.county,o.plan_id,o.code,o.sha,
        count(r.npi) matches,coalesce(bool_or(exact_name),false) any_exact,
        bool_and(coalesce(exact_name and members=1 and names=1,false)) clean
        from offerings o left join reviewed r using(state,county,sha,code)
        where basket_unit and not prior and (o.network=r.route or r.route is null)
        group by all""")
    if (
        db.execute("select count(*) from impact").fetchone()
        != db.execute(
            "select count(*) from offerings where basket_unit and not prior"
        ).fetchone()
    ):
        raise ValueError("Incomplete coverage reconciliation")
    return db.execute("""select state,count(*) units,countif(matches=0) missing,
        countif(not any_exact) without_exact,countif(clean) single_name_singleton
        from impact group by grouping sets ((state),()) order by state""").fetchall()


def check_raw(item, expected):
    """Match exact provider reference, legal entity and unconditional raw terms."""
    import gzip
    from collections import defaultdict

    import ijson

    from scripts.marketplace_ne_billing import term
    from scripts.wa_storage import ROOT

    digest = item["digest"]
    path = ROOT / "archive/blobs" / digest[:2] / (digest + ".gz")
    if hashfile(path) != digest:
        raise ValueError("Changed raw admission disclosure")
    seen = set()
    amounts = defaultdict(list)
    with gzip.open(path) as f:
        for g in ijson.items(f, "provider_references.item"):
            gid = g["provider_group_id"]
            if gid not in expected:
                continue
            (member,) = g["provider_groups"]
            npi, name, tin, _ = expected[gid]
            if (
                gid in seen
                or g["network_name"] != [item["network"]]
                or member["npi"] != [npi]
                or member["tin"]["type"] != "ein"
                or member["tin"]["value"] != tin
                or member["tin"]["business_name"] != name
            ):
                raise ValueError("Changed reference")
            seen.add(gid)
    if seen != expected.keys():
        raise ValueError("Missing reference")
    with gzip.open(path) as f:
        for r in ijson.items(f, "in_network.item"):
            if r["billing_code_type"] != "MS-DRG" or r["billing_code"] not in (
                "0788",
                "0807",
            ):
                continue
            for part in r["negotiated_rates"]:
                for gid in set(part.get("provider_references", [])) & seen:
                    if r["negotiation_arrangement"] != "ffs":
                        raise ValueError("Unexpected arrangement")
                    amounts[gid, "MS-DRG-" + r["billing_code"][-3:]].extend(
                        part["negotiated_prices"]
                    )
    for gid, (_, _, _, prices) in expected.items():
        for code, cents in prices.items():
            if term(amounts[gid, code]) != cents:
                raise ValueError("Unverified amount")
    return sum(len(v[3]) for v in expected.values())


def raw_review(db):
    results = {}
    for item in admissions():
        rows = db.execute(
            """select distinct provider_group_id,npi,business_name,tin,code,cents
            from reviewed join impact using(state,county,sha,code)
            where clean and sha=? and state in ('LA','TX','TN')""",
            [item["digest"]],
        ).fetchall()
        expected = {}
        for gid, npi, name, tin, code, cents in rows:
            entry = expected.setdefault(gid, (npi, name, tin, {}))
            if (
                entry[:3] != (npi, name, tin)
                or entry[3].setdefault(code, cents) != cents
            ):
                raise ValueError("Conflicting source identity or amount")
        if expected:
            results[item["state"]] = check_raw(item, expected)
    return results


if __name__ == "__main__":
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "600MB", "max_temp_directory_size": "0GB"}
    ) as conn:
        print(screen(conn, Path(sys.argv[1])))
        print(
            conn.execute("""select count(distinct sha),count(distinct npi),
            count(distinct npi) filter(not exact_name),count(distinct sha) filter(not exact_name)
            from reviewed""").fetchall()
        )
        if "--raw" in sys.argv:
            print(raw_review(conn))

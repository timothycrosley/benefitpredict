"""Apply identical aggregate vetoes and reviewed witnesses to common 2027 keys.

Read-only, offline diagnostic. No provider identity, admission or price credit.
"""

import argparse
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

import duckdb

from scripts.marketplace_service_index import load
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests.benchmark_marketplace_production import (
    BROAD,
    EXPORT,
    MANIFEST,
    RECEIPTS,
    REPORTS,
    SCORES,
    delta,
    totals,
    unpack,
    verify,
)

PREVIOUS = (
    REPORTS
    / "national-coordination/integration/production-comparison-i98w2ylx/comparison.json"
)
BASE = EXPORT.parent
PANEL = BASE / "participation-zwptuwcg"
HOLD = BASE / "review-lg2ivqqj/inventory.sqlite"
HOLD_SHA = "0a7b13c42d0459ce0186bc6e21e9e115753f89a06333e371fa45cac13b27a13e"
PANEL_SHA = "1bc148317a812c8abc0d7896eaf41841260de1a5d7667152861900d936721c69"
CFG = {
    "threads": 1,
    "memory_limit": "540MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def details(path, sha):
    return json.loads(Path(verify(path, sha)).read_bytes())


def holds():
    wal = Path(str(HOLD) + "-wal")
    require(not wal.exists() or not wal.stat().st_size, "Uncheckpointed review")
    con = sqlite3.connect(f"file:{HOLD}?mode=ro&immutable=1", uri=True)
    try:
        rows = con.execute(
            "select * from rate_overlap_hold order by state,plan_id,county"
        ).fetchall()
    finally:
        con.close()
    require(
        hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
        == HOLD_SHA,
        "Changed holds",
    )
    return {
        (st, county, plan): (network, n) for st, plan, county, network, n, *_ in rows
    }


def common(d):
    earlier = details(
        PREVIOUS, "34c17920856bd0dd855376bbb909faa1e4b8fba3693b5cd1e0025d4adf52810b"
    )
    name, sha = list(SCORES.items())[-1]
    source = REPORTS / name
    files = details(source / "report.json", sha)["files"]
    export = details(EXPORT / "manifest.json", MANIFEST)
    require(
        export["inputs"]["participation"] == str(PANEL)
        and files["services.parquet"] == export["service_index"]["baseline"],
        "Export drift",
    )
    for f, table in [
        ("measures", "measures"),
        ("services", "after_rates"),
        ("before_services", "before_rates"),
        ("basket", "basket"),
    ]:
        p = f + ".parquet"
        d.read_parquet(verify(source / p, files[p])).create_view(table)
    d.execute(
        "create table codes as select code,row_number() over(order by code)::int idx from basket"
    )
    release = unpack(
        d.execute("""with masks as (
        select state,county,network,bitstring_agg(idx,1,256)::varchar bits
        from (from after_rates where state not in (select state from before_rates) union all from before_rates)
        join codes using(code) group by all)
        select state,fips,plan_id,network,local_services,bits
        from measures left join masks using(state,county,network) where not candidate""").fetchall()
    )
    for f, table, hashes in [
        ("services", "live", export["service_index"]["markets"]),
        ("coverage", "cover", export["coverage"]),
    ]:
        d.read_parquet(
            [verify(EXPORT / s / (f + ".parquet"), sha) for s, sha in hashes.items()]
        ).create_view(table)
    private = unpack(
        d.execute("""with m as (select state,county,plan_id,min(network) network,bitstring_agg(idx,1,256)::varchar bits
    from live join codes using(code) group by all)
    select state,county,plan_id,network,priced_services,bits from cover left join m using(state,county,plan_id)""").fetchall()
    )
    require(
        totals(release) == earlier["rescored"]
        and totals(private) == earlier["private_candidate"],
        "Coverage drift",
    )
    shared = release.keys() & private.keys()
    return {k: release[k] for k in shared}, {k: private[k] for k in shared}


def aggregate(d):
    release, private = common(d)
    held = holds()
    affected = {}
    cleaned = release.copy()
    for key, (network, n) in held.items():
        if key in release and release[key][1] == network:
            mask = release[key][0]
            if mask:
                affected[key] = release[key]
                cleaned[key] = 0, network
    other = {k: v for k, v in release.items() if k not in affected}
    retained = {k: private[k] for k in other}
    return (
        {
            "common_release": totals(release),
            "common_candidate": totals(private),
            "held_common_release": totals(affected),
            "same_aggregate_veto_release": totals(cleaned),
            "after_aggregate_veto": delta(cleaned, private),
            "outside_positive_release_holds": delta(other, retained),
            "within_positive_release_holds": delta(
                affected, {k: private[k] for k in affected}
            ),
        },
        affected,
        private,
    )


def witnesses(d, st, affected, private, sha):
    # Use canonical common keys only. Renewed or remapped IDs are not linked here.
    target = [(county, p, n) for (s, county, p), (_, n) in affected.items() if s == st]
    load(d, "target", "county plan_id network", target)
    q = d.execute
    _, pin = json.loads((RECEIPTS / "audit" / st).read_bytes())
    proof = details(BROAD / "public" / st / "snapshot.json", pin)
    for name in ("prices", "providers"):
        f = name + ".parquet"
        d.read_parquet(
            verify(BROAD / "release" / st / f, proof["sha256"][f])
        ).create_view(name, replace=True)
    d.read_parquet(verify(PANEL / st / "participation.parquet", sha)).create_view(
        "w", replace=True
    )
    # A compact release row gets the same proof only for unambiguous source,
    # cents and exact provider alias, with all shared billing dimensions.
    q("""create or replace temp macro proof(c,n,k,b,r,m,s,p,h,o,y) as
          unhex(sha256(to_json([c::varchar,n::varchar,k::varchar,b::varchar,r::varchar,m::varchar,
            s::date::varchar,p::bigint::varchar,h::varchar,o::varchar,y::varchar])))""")
    q("""create or replace temp table release_units as
        with rates as (
        select county,network,code,provider_id,basis,role,modifier,snapshot,cents[1] cents,sources[1] source_sha
        from prices semi join codes using(code) semi join target using(county,network)
        where basis='negotiated' and len(cents)=1 and len(sources)=1 and cents[1]>0)
        select distinct proof(county,network,code,basis,role,modifier,snapshot,cents,source_sha,provider,city) witness
        from rates join (
          select county,provider_id,provider,city from providers
          qualify count(*) over(partition by county,provider,city)=1
        ) using(county,provider_id)
        """)
    q(
        """create or replace temp table eligible as select county,plan_id,network,code,source_digests
         from live semi join target using(county,plan_id,network)
         where state=? and inferred_product""",
        [st],
    )
    q(
        """create or replace temp table replay as
         with screened as (
         select county,plan_id,network,code,idx,proof(county,network,code,basis,role,modifier,snapshot,cents,source_sha,provider,city) witness
         from w join codes using(code) join eligible using(county,plan_id,network,code)
         where state=? and year=2027 and disclosure_level='product' and basis='negotiated'
         and list_contains(string_split(source_digests,','),source_sha) and cents>0
         and snapshot<=date '2026-12-25' and expiration_date>=date '2027-01-01'
         and directory_date between date '2025-12-25' and date '2026-12-25')
         select county,plan_id,network,code,idx,count(*) links,count(r.witness) matched
         from screened left join release_units r
         using(witness)
         group by all""",
        [st],
    )
    bynet = q(
        """select network,sum(links),sum(matched),count(*),countif(matched>0) from replay group by all"""
    ).fetchall()
    screened = {}
    paired = {}
    for c, p, n in target:
        paired[st, c, p] = screened[st, c, p] = (0, n)
    for (
        c,
        p,
        n,
        bits,
        old,
    ) in q("""select county,plan_id,network,bitstring_agg(idx,1,256)::varchar,
      (bitstring_agg(idx,1,256) filter(matched>0))::varchar from replay group by all""").fetchall():
        k = st, c, p
        mask = affected[k][0]
        new = int(bits, 2)
        prior = int(old or "0", 2)
        require(new & ~private[k][0] == 0 and prior & ~new == 0, "Witness mismatch")
        paired[k] = prior & mask, n
        screened[k] = new, n
    return {
        "prior": totals({k: affected[k] for k in paired}),
        "paired_release": totals(paired),
        "paired_candidate": totals(screened),
        "candidate_total": totals({k: private[k] for k in paired}),
        "change": delta(paired, screened)["total"],
        "network": {
            n: {"links": a, "shared_links": b, "units": c, "shared_units": e}
            for n, a, b, c, e in bynet
        },
    }


def combine(result):
    rows = result["witness"]
    old = result["within_positive_release_holds"]["states"]
    require(
        {s for s, v in old.items() if v["right"]} == rows.keys(),
        "Incomplete affected markets",
    )
    for st, r in rows.items():
        require(
            r["candidate_total"] == r["paired_candidate"]
            and r["prior"]["units"] == old[st]["left"]
            and r["paired_candidate"]["units"] == old[st]["right"],
            f"Witness coverage mismatch {st}",
        )
    baseline = result["same_aggregate_veto_release"]
    current = result["common_candidate"]
    paired = {}
    for field in ("priced_listings", "units"):
        exact = sum(i["paired_release"][field] for i in rows.values())
        new = sum(i["paired_candidate"][field] for i in rows.values())
        credit = baseline[field] + exact
        paired[field] = {
            "published_with_reviewed_proof": credit,
            "candidate": current[field],
            "difference": current[field] - credit,
            "held_published_matching": exact,
            "held_candidate": new,
            "held_difference": new - exact,
        }
    result["paired_comparison"] = paired
    result["no_surviving_candidate_evidence"] = sorted(old.keys() - rows.keys())
    result["limits"] = [
        "Retrospective comparison conditional on reviewed candidate links. It cannot discover valid links absent from that sample.",
        "Release requires a single amount and source, uniquely named provider and city per county, and matching network, code, role, modifier, basis, snapshot, source digest and cents. The proof is scoped to the same plan and county.",
        "Release lacks TIN/NPI, POS, expiration, class and setting. A matching tuple does not prove identical underlying provider assignment or independent participation.",
        "Other common listings retain prior aggregate counts. No inference of current negotiation or of missing rates from unmatched compact aliases.",
    ]
    print(paired)


def run(states, finish):

    with reservation(2000000), duckdb.connect(config=CFG) as d:
        result, affected, private = aggregate(d)
        print(
            result["held_common_release"],
            result["after_aggregate_veto"]["total"],
            flush=True,
        )
        result["scope"] = (
            "PY2027 identical plan + county keys. Aggregate exclusion on matched old routes only. No current credit implied. Witness replay is retrospective, restricted to affected positive keys with unchanged ID and exact network. No publication-era participation inferred."
        )
        result["hold"] = HOLD_SHA
        result["candidate"] = MANIFEST
        result["participation"] = PANEL_SHA
        result["witness"] = {}
        m = details(PANEL / "manifest.json", PANEL_SHA)
        for st in states:
            r = witnesses(d, st, affected, private, m["states"][st]["sha256"])
            result["witness"][st] = r
            print(
                st, r["prior"], r["paired_release"], r["paired_candidate"], flush=True
            )
        if finish:
            batches = {
                "policy-parity-0bxeibca": "f1835a6a6c90f27e1c7969fd5c75e862e7e4dc80b5b1151693f9f3823125a5cc",
                "policy-parity-_ynavo6p": "7ba88161dc26a8fd084c5238ac634952c93969085e89054b632464cb458f74eb",
            }
            for name, sha in batches.items():
                old = details(PREVIOUS.parent.parent / name / "paired.json", sha)
                rows = old.pop("witness")
                require(
                    all(result[k] == v for k, v in old.items())
                    and not rows.keys() & result["witness"].keys(),
                    "Different benchmark",
                )
                result["witness"].update(rows)
            result["included_reports"] = batches
            combine(result)
        out = (
            Path(
                tempfile.mkdtemp(
                    prefix="policy-parity-",
                    dir=data_directory(REPORTS / "national-coordination/integration"),
                )
            )
            / "paired.json"
        )
        out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print(out, hashfile(out))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("states", nargs="*", default=["TX"])
    parser.add_argument(
        "--finish",
        action="store_true",
        help="Combine IA LA MI NE with pinned Texas and 14-market replays",
    )
    args = parser.parse_args()
    run(args.states, args.finish)

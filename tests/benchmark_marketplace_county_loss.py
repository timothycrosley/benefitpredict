"""Independently reconcile plan-county pricing holds using immutable offline snapshots.

Run PYTHONPATH=.:src .venv/bin/python -B tests/benchmark_marketplace_county_loss.py
No output files. Counts describe associations, not verified price coverage.
"""

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import duckdb

from scripts.marketplace_benchmark_check import snapshot
from scripts.wa_storage import ROOT

BASE = ROOT / "staging/national-coverage"
REVIEW = BASE / "review-lg2ivqqj"


def ensure(condition, label):
    if not condition:
        raise ValueError(label)


def pin(keys, expected):
    actual = hashlib.sha256(
        json.dumps(sorted(keys), separators=(",", ":")).encode()
    ).hexdigest()
    ensure(actual == expected, "Source roster drift")


def prior_sets(db):
    paths = {
        k: Path(v)
        for k, v in db.execute(
            "select name,version from imported where name in ('score','admissions')"
        )
    }
    score = paths["score"]
    meta = json.loads((score / "report.json").read_bytes())
    with duckdb.connect(
        ":memory:",
        config={
            "threads": 1,
            "memory_limit": "180MB",
            "max_temp_directory_size": "0B",
            "temp_directory": "",
        },
    ) as q:
        base = q.execute(
            "select state,plan_id,county,network,original_status,evidence from read_parquet(?) where candidate",
            [str(score / "measures.parquet")],
        ).fetchall()
        networks = {(s, p, c): (s, n) for s, p, c, n, _, _ in base}
        raw = {(s, p, c) for s, p, c, _, status, _ in base if status == "priced"}
        for name in ("continuity", "new_local"):
            raw.update(
                q.execute(
                    "select state,plan_id,county from read_parquet(?)",
                    [str(score / (name + ".parquet"))],
                ).fetchall()
            )
        for state in ("NY", "TX", "FL", "GA"):
            build = (
                "ny-exchange-l95ysgc3"
                if state == "NY"
                else meta["billing"]["candidate"]
            )
            path = BASE / build / state / "prices.parquet"
            keys = set(
                q.execute(
                    "select distinct network,county from read_parquet(?)", [str(path)]
                ).fetchall()
            )
            raw.update(
                (s, p, c)
                for s, p, c, n, _, b in base
                if s == state and b == "inferred product match" and (n, c) in keys
            )
        routes = set(
            q.execute(
                "select distinct state,route from read_parquet(?) where route is not null",
                [str(paths["admissions"] / "facilities.parquet")],
            ).fetchall()
        )
    inpatient = {key for key in raw if networks[key] in routes}
    pin(raw, "ab592a0760c072ae839d5751d6f85000f57dd3f49dc927ca2e9c00f4d96d28d6")
    pin(inpatient, "6ee377f139e6b3d73c6934be7f1a21ea94f8014e0917eb1ed126b24715716e54")
    raw.update(
        db.execute(
            "select state,plan,county from offering join official_supply using(state,plan,county) where network is not null"
        )
    )
    for s, p, c, issuer, n in db.execute(
        "select state,plan,county,issuer,network from offering where prior='missing route' and basis='inferred product match'"
    ):
        if (s in {"PA", "NJ", "NV"} and n == f"{issuer}:{s}N001:2027") or (s, n) in {
            ("ND", "37160:NDN001:2027"),
            ("AL", "69461:AL:EXGN"),
        }:
            raw.add((s, p, c))
    return raw, inpatient


def coverage(keys):
    return {"offerings": len(keys), "plans": len({(s, p) for s, p, _ in keys})}


def reconcile(db, ledger=None):
    raw, ip = prior_sets(db)
    overlap = {
        (s, p, c): units
        for s, p, c, units in db.execute(
            "select state,plan_id,county,services from rate_overlap_hold"
        )
    }
    current = {
        (s, p, c)
        for s, p, c in db.execute(
            "select state,plan,county from current_basket where current_services>0"
        )
    }
    restored = overlap.keys() & current
    approved = set(
        db.execute("""select state,plan,county from facility f where f.routed=1 and f.basket=1 and exists(
        select 1 from hospital_unit h join offering o using(state,plan,county,network)
        where h.state=f.state and h.county=f.county and h.plan=f.plan and h.code=f.code and h.sha=f.sha
        and h.network=f.route and h.basket=1 and h.prior=0)""")
    )
    ensure(not ip.intersection(overlap), "Inpatient and other overlap")
    recovered = approved | restored
    lost_ip = ip - recovered
    lost_other = raw.intersection(overlap) - recovered
    lost = lost_ip | lost_other
    after = (raw - lost) | recovered
    result = {
        "raw": coverage(raw),
        "inherited_exgn": coverage(ip),
        "held_exgn": coverage(lost_ip),
        "held_other": coverage(lost_other),
        "restored_exgn": coverage(ip & recovered),
        "new_reviewed": coverage(recovered - raw),
        "overlap_outside_original": coverage(overlap.keys() - raw),
        "overlap_restored": coverage(restored),
    }
    expanded = json.loads((REVIEW / "progress.json").read_bytes())["expanded"]
    ensure(result == expanded["any_price_adjustment"], str(result))
    ensure(
        coverage(after)
        == {k: expanded["any_price_" + k] for k in ("plans", "offerings")},
        "Current totals drift",
    )
    details = breakdown(db, lost_ip, lost_other, ip, approved, raw, ledger)
    ensure(
        len(raw) - len(after) == 13207 and not current - after and not lost & current,
        "Loss cohort drift",
    )
    return {
        "details": details,
        "changes": result,
        "net": len(raw) - len(after),
        "lost": coverage(lost),
        "after": coverage(after),
        "basket_excluded": coverage(current - after),
        "after_not_in_basket": coverage(after - current),
        "recovered_outside_original": coverage(restored - raw),
        "approved_outside_original": coverage(approved - raw),
        "overlap_lost_zero_basket": sum(not overlap[k] for k in lost_other),
        "overlap_lost_units": sum(overlap[k] for k in lost_other),
        "overlap_issuer": Counter(p[:7] for _, p, _ in lost_other),
        "ip_issuer": Counter(p[:7] for _, p, _ in lost_ip),
    }


def ga_review(lost_other):
    folder = ROOT / "reports/national-discovery/ga-oscar-conflict-0yqbwkck"
    raw = (folder / "manifest.json").read_bytes()
    ensure(
        hashlib.sha256(raw).hexdigest()
        == "1d7f5035dbe22cce6da54c7a9c3278d5f0cc5e65203eb8e2f55ed040cf55eed8",
        "Georgia Oscar manifest drift",
    )
    paths = []
    for panel, info in json.loads(raw)["panels"].items():
        path = folder / f"held_{panel}.parquet"
        ensure(
            hashlib.sha256(path.read_bytes()).hexdigest() == info[path.name],
            "Georgia Oscar evidence drift",
        )
        paths.append(str(path))
    links = defaultdict(set)
    with duckdb.connect(
        ":memory:",
        config={
            "threads": 1,
            "memory_limit": "100MB",
            "max_temp_directory_size": "0B",
            "temp_directory": "",
        },
    ) as q:
        for p, c, code in q.execute(
            """select distinct plan_id,county,code from read_parquet(?) where consistent
                 and not coalesce(same_ein_conflict,false) and bills=1 and amounts=1 and credit=0
                 and list_contains(string_split(service_codes,','),'11')""",
            [paths],
        ).fetchall():
            links["GA", p, c].add(code)
        sites = q.execute(
            """select county,count(distinct plan_id),count(distinct ein),count(distinct npi) from read_parquet(?) group by county order by county""",
            [paths],
        ).fetchall()
    ensure(
        all(len(v) == 6 for v in links.values())
        and len(links) == 234
        and links.keys() <= lost_other,
        "Georgia Oscar lead drift",
    )
    return {
        "listings": len(links),
        "units": sum(map(len, links.values())),
        "credit": 0,
        "counties": {c: {"plans": p, "billers": b, "npis": n} for c, p, b, n in sites},
    }


def breakdown(db, lost_ip, lost_other, ip, approved, raw, ledger):
    linked = set(db.execute("select state,plan,county from facility where basket"))
    ad = set(
        db.execute(
            "select state,plan,county from admission_hold where basket and reason='unverified billing organization'"
        )
    )
    matches = set(
        db.execute("""select a.state,a.plan,a.county from admission_hold a join facility f using(state,plan,county,sha,code)
            where a.basket=1 and f.basket=1 and a.reason='unverified billing organization'""")
    )
    clinicians = set(db.execute("select state,plan,county from clinician_unit"))
    held_secondary = set(
        db.execute("select state,plan,county from admission_hold where basket=0")
    )
    off = defaultdict(set)
    for s, p, c, status in db.execute(
        "select state,plan,county,status from held_ambetter_office"
    ):
        off[status].add((s, p, c))
    sites = set(
        db.execute("select state,plan,county from held_site_review where basket")
    )
    categories = Counter()
    reasons_by_key = {}
    ga = ga_review(lost_other)

    reasons = Counter()
    for (
        s,
        p,
        c,
        carrier,
        market,
        la,
        variant,
        other,
    ) in db.execute("""select o.state,o.plan,o.county,o.carrier,m.reason,l.reason,v.reason,t.reason
            from offering o join rate_overlap_hold h on (o.state,o.plan,o.county)=(h.state,h.plan_id,h.county)
            left join market_conflict m on m.network=o.network
            left join la_market_hold l on (o.plan,o.network)=(l.plan,l.network)
            left join variant_market_hold v on (o.plan,o.network)=(v.plan,v.network)
            left join variant_only_hold t on (o.plan,o.network)=(t.plan,t.network)"""):
        if (s, p, c) not in lost_other:
            continue
        labels = [
            name
            for name, flag in (
                ("group_only", market),
                ("la_market", la),
                ("variant_market", variant),
                ("variant_only", other),
            )
            if flag
        ]
        reason = (
            "+".join(labels)
            if labels
            else (
                "oscar_ga"
                if p.startswith("58081GA")
                else "oscar"
                if "oscar" in carrier.lower()
                else "bcbs_tx"
                if p.startswith("33602TX")
                else "centene"
            )
        )
        if reason == "centene":
            ensure(
                "Ambetter" in carrier or p.startswith(("72001KY", "27833IL")),
                "Unknown screened issuer",
            )
        reasons[reason] += 1
        reasons_by_key[(s, p, c)] = reason
    for key in lost_ip:
        categories[
            "admission_and_directory"
            if key in ad and key in linked
            else "admission_only"
            if key in ad
            else "directory_only"
            if key in linked
            else "neither"
        ] += 1
        reasons_by_key[key] = "exgn_held"
    ensure(
        set(reasons_by_key) == lost_ip | lost_other
        and sum(reasons.values()) == len(lost_other),
        "Incomplete hold attribution",
    )
    ensure(
        (lost_ip & ad & linked) == (lost_ip & matches),
        "Nonmatching admission and directory",
    )
    if ledger is not None:
        ledger.extend((*k, v) for k, v in sorted(reasons_by_key.items()))
        ledger.extend((*k, "new_reviewed") for k in sorted(approved - raw))
    prospects = set.union(*off.values()) & lost_other
    return {
        "ga_primary_review": ga,
        "ip_exact_code_sha": len(lost_ip & matches),
        "clinician_lost": len(clinicians & (lost_ip | lost_other)),
        "ip_nonbasket_only": len((lost_ip - ad) & held_secondary),
        "gross_ip_evidence": dict(categories),
        "gross_other_causes": dict(reasons),
        "office_scope": {
            status: len(keys & lost_other) for status, keys in off.items()
        },
        "office_any": len(prospects),
        "office_by_issuer": Counter(p[:7] for _, p, _ in prospects),
        "held_site_intersect": len(lost_other & sites),
        "office_site_overlap": len(sites & prospects),
        "approved_ip": Counter(p[:7] for _, p, _ in approved & ip),
        "approved_new": Counter(p[:7] for _, p, _ in approved - raw),
        "ip_ad_directory": Counter(p[:7] for _, p, _ in lost_ip & ad & linked),
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keys",
        action="store_true",
        help="Include the complete private list of state, plan, county and cause for every change.",
    )
    args = parser.parse_args()
    before = snapshot(REVIEW)
    ledger = [] if args.keys else None
    with closing(sqlite3.connect(before[0], uri=True)) as db:
        db.execute("pragma query_only=on")
        db.execute("pragma temp_store=memory")
        result = reconcile(db, ledger)
    ensure(before == snapshot(REVIEW), "Inventory changed during review")
    if ledger is not None:
        result["changes_by_key"] = ledger
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

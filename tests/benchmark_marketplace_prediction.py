"""Offline leave-billing-group-and-site-out fee diagnostics. No price admission."""

import gzip
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path
from statistics import median

import duckdb

from scripts import marketplace_in_distance as ind
from scripts import marketplace_nh_distance as nh
from scripts import marketplace_wellpoint_distance as wp
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation

CONFIG = {
    "threads": 1,
    "max_temp_directory_size": "0GB",
    "memory_limit": "480MB",
    "preserve_insertion_order": False,
}
MIN_GROUPS = 5


def source(d, stack, state):
    if state in wp.CACHE:
        route = wp.attach(d, stack, state)
        reg = wp.registry(d, state)
        wp.identities(d)
        _, matched = wp.screen(d, state, route)
        folder, pin = wp.CACHE[state]
        path = wp.REPORTS / folder / "units.json.gz"
        require(hashfile(path) == pin, "Projection drift")
        raw = json.loads(gzip.decompress(path.read_bytes()))
        require(
            (reg, matched) == (raw["registry_projection"], raw["retained_links"]),
            "Identity drift",
        )
        d.execute("""create temp view witnesses as
           select distinct s.county,s.provider_id,l.provider,l.city,l.postal,s.billing_npi,s.npi,s.org
           from (select distinct county,provider_id,billing_npi,npi,org from support) s
           join locations l using(county,provider_id) where l.usable""")
        # Existing screen enforces exact fee support at every eligible site.
        d.execute("drop table mapped")
        d.execute("drop table eligible")
        d.execute("drop table direct")
    elif state == "NH":
        nh.load(d)
        nh.professional(d)
        nh.facilities(d)
        d.execute("""create temp view witnesses as
           with safe as (select county,provider,city from links group by all having bool_and(valid)
           and count(distinct(part,provider_id,org,billing_npi,postal))=1)
           select * from links semi join safe using(county,provider,city)""")
    else:
        require(state == "IN", "Unknown market")
        ind.inputs(d)
        require(
            hashfile(ind.PART) == hashfile(wp.PART / state / "participation.parquet"),
            "IN package mismatch",
        )
        d.execute(
            """create temp view witnesses as
           select s.*,p.provider,p.city,a.postal from s join practices p using(county,provider_id,org)
           join read_parquet('"""
            + str(ind.REG / "registry.parquet")
            + """') a on a.npi=s.npi and a.county=s.county
           where a.state='IN' and s.tier='PARTICIPATING' and s.basis='fee schedule' and s.modifier=''
            and s.snapshot=date '2026-12-01' and s.last_updated_on=date '2026-12-17'"""
        )


def groups(d):
    # Connect billing aliases and shared rendering NPIs before any price evaluation.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def merge(x, y):
        parent[find(x)] = find(y)

    for bill, npi, org, provider in d.execute(
        "select distinct billing_npi,npi,org,provider from witnesses order by all"
    ).fetchall():
        require(all([bill, npi, org, provider]), "Missing biller")
        for k in [
            npi,
            "o" + re.sub(r"\W+", "", org.upper()),
            "p" + re.sub(r"\W+", "", provider.upper()),
        ]:
            merge(k, bill)
    return {k: find(k) for k in parent}


def universe(state, manifest):
    path = wp.PART / state / "participation.parquet"
    require(
        hashfile(path) == manifest["states"][state]["sha256"], "Participation drift"
    )
    with duckdb.connect(config=CONFIG) as d, ExitStack() as stack:
        source(d, stack, state)
        d.read_parquet(path).create_view("package")
        d.execute("""create temp view fees as from package where disclosure_level='plan'
          and year=2027 and basis='fee schedule' and billing_class='professional' and setting='outpatient'
          and snapshot=date '2026-12-01' and directory_date=date '2026-12-17' and modifier=''""")
        direct = d.execute(
            """select count(*),count(distinct(plan_id,county,code)),count(distinct (network,role,code,county,provider,city,cents,source_sha)) from fees"""
        ).fetchall()[0]
        meta = next(
            r
            for r in manifest["states"][state]["stats"]
            if r["disclosure_level"] == "plan" and r["billing_class"] == "professional"
        )
        require(
            direct[:2] == (meta["price_links"], meta["services"]),
            "Incomplete direct fee set",
        )
        ids = groups(d)
        # A display price needs one unambiguous billing NPI and one corroborated ZIP area.
        matched_clause = (
            ""
            if state in wp.CACHE
            else "semi join witnesses w using(county,plan_id,network,code,role,provider,city,cents)"
        )
        d.execute(f"""create temp table assessed as
        with sites as (select county,provider,city,min(postal) postal,min(billing_npi) bill from witnesses
        group by all having count(distinct(postal,billing_npi))=1 and bool_and(postal is not null and billing_npi is not null))
        select f.*,s.bill,s.postal from fees f join sites s using(county,provider,city)
        {matched_clause}
        where cents>0 and regexp_full_match(s.postal,'[0-9]{{5}}')""")
        pairs = d.execute(
            "select count(distinct(plan_id,county,code)) from assessed"
        ).fetchall()[0][0]
        rows = d.execute("""select network,role,code,source_sha,county,upper(trim(city)),postal,bill,provider,cents,count(*) mult
                    from assessed group by all order by all""").fetchall()
    if state in wp.CACHE:
        cache = wp.REPORTS / wp.CACHE[state][0] / "units.json.gz"
        require(
            sum(r[-1] for r in rows)
            == json.loads(gzip.decompress(cache.read_bytes()))["retained_links"],
            "Site count mismatch",
        )
    return direct, pairs, ids, rows


def percent(values, p):
    if not values:
        return None
    return sorted(values)[math.ceil(len(values) * p) - 1]


def metrics(values):
    if not values:
        return {"observations": 0}
    n = len(values)
    ae = [abs(r[0] - r[1]) for r in values]
    ape = [a / r[0] for a, r in zip(ae, values, strict=True)]
    return {
        "observations": n,
        "plan_links": sum(r[4] for r in values),
        "mean_absolute_usd": round(sum(ae) / n / 100, 3),
        "median_absolute_usd": round(median(ae) / 100, 3),
        "median_absolute_pct": round(100 * median(ape), 3),
        "p90_absolute_pct": round(100 * percent(ape, 0.9), 3),
        "within_10pct": sum(x <= 0.1 for x in ape) / n,
        "within_20pct": sum(x <= 0.2 for x in ape) / n,
        "exact_cent_fraction": ae.count(0) / n,
        "interval_coverage": sum(lo <= actual <= hi for actual, _, lo, hi, _ in values)
        / n,
        "median_width_usd": median(hi - lo for _, _, lo, hi, _ in values) / 100,
        "mean_width_usd": round(
            sum(hi - lo for _, _, lo, hi, _ in values) / 100 / n, 3
        ),
    }


def evaluate(ids, rows):
    # All plans reusing an observation leave the sample together.
    strata = defaultdict(list)
    sites = defaultdict(set)
    for (
        net,
        role,
        code,
        sha,
        county,
        city,
        postal,
        bill,
        _provider,
        cents,
        mult,
    ) in rows:
        group = ids[bill]
        require(city and postal and cents > 0, "Absent evidence")
        sites[group].update((city, postal))
        strata[net, role, code, sha].append((group, county, cents, mult))
    results = defaultdict(list)
    misses = Counter()
    for sample in strata.values():
        donors = defaultdict(list)
        for g, c, a, _ in sample:
            donors[g, c].append(a)
        orgs = [(g, c, median(a)) for (g, c), a in donors.items()]
        predictions = {}
        for g, c, actual, weight in sample:
            if (g, c) not in predictions:
                local = {}
                outside = defaultdict(list)
                for peer, region, amount in orgs:
                    if peer == g or sites[peer] & sites[g]:
                        continue
                    if region == c:
                        local[peer] = amount
                    else:
                        outside[peer].append(amount)
                if len(local) >= MIN_GROUPS:
                    scope = "same_county"
                    values = list(local.values())
                else:
                    scope = "other_counties"
                    values = [median(v) for k, v in outside.items() if k not in local]
                predictions[g, c] = (
                    (scope, median(values), percent(values, 0.1), percent(values, 0.9))
                    if len(values) >= MIN_GROUPS
                    else None
                )
            pick = predictions[g, c]
            if pick is None:
                misses["no_peer_observations"] += 1
                misses["no_peer_plan_links"] += weight
            else:
                scope, estimate, lo, hi = pick
                results[scope].append((actual, estimate, lo, hi, weight))
    return results, misses, len(sites)


def main():
    with reservation(2000000):
        path = wp.PART / "manifest.json"
        require(hashfile(path) == wp.PARENT, "Unknown parent")
        manifest = json.loads(path.read_bytes())
        summary = {
            "parent": wp.PARENT,
            "credit": 0,
            "states": {},
            "scope": "Outpatient professional posted fee schedules on 2026-12-01 matched to plan participation on Dec 17. No inferred products, claim payments or allowed-amount targets. Role and code exact. Service POS, units, expiration and operating street are not independently verified in the participant export.",
            "holdout": "Leave out all plans sharing a billing NPI, rendering NPI, organization or display alias transitively. Exclude all peers sharing any held city or postal area, a conservative site proxy. No claim that billing identities represent independent owners.",
            "method": "Pre-specified matching within state, network, code, role and price digest. Median across at least five other billing components. One median per component and county. If insufficient within county, use only other counties, one median per component across counties. Exclude any peer represented locally. Intervals are empirical nearest-rank 10th to 90th donor percentiles. No calibration or fitting.",
            "weighting": "One vote per distinct observed practice, city, county, network, role, code, amount and source. Repeated plan associations collapsed. Metrics conditional on eligibility and support, unweighted by enrollees. Exact-cent hit is an error metric only.",
        }
        whole = defaultdict(list)
        for state in ["NH", "IN", "FL", "TX"]:
            direct, pairs, ids, rows = universe(state, manifest)
            results, misses, n_groups = evaluate(ids, rows)
            total = sum(x[-1] for x in rows)
            merged = []
            for scope in ("same_county", "other_counties"):
                whole[scope].extend(results[scope])
                merged.extend(results[scope])
            require(
                len(merged) + misses["no_peer_observations"] == len(rows)
                and total == sum(r[-1] for r in merged) + misses["no_peer_plan_links"],
                "Universe drift",
            )
            summary["states"][state] = {
                "links": direct[0],
                "plan_county_codes": direct[1],
                "observations": direct[2],
                "eligible_links": total,
                "eligible_plan_county_codes": pairs,
                "eligible_observations": len(rows),
                "unresolved_site_or_biller_links": direct[0] - total,
                "unresolved_site_or_biller_observations": direct[2] - len(rows),
                "components": n_groups,
                "misses": dict(misses),
                "combined": metrics(merged),
                **{k: metrics(v) for k, v in results.items()},
            }
            print(state, total, len(rows), len(merged), flush=True)
        with duckdb.connect(config=CONFIG) as d:
            rows = d.execute(
                """select state, billing_class,basis,count(*),count(distinct (plan_id,county,code)),count(distinct(provider,city)),
                     count(distinct(network,code,role,county,provider,city,cents,source_sha)) from read_parquet(?)
                     where disclosure_level='plan' and billing_class='institutional' group by all order by all""",
                [str(wp.PART / "*" / "participation.parquet")],
            ).fetchall()
        require(
            len(rows) == 2 and all(r[0] == "NH" and r[5] == 1 for r in rows),
            "Check institutional holdout",
        )
        summary["institutional"] = {
            r[2]: {
                "state": r[0],
                "links": r[3],
                "plan_county_codes": r[4],
                "sites": r[5],
                "observations": r[6],
                "predictions": 0,
                "missed_links": r[3],
                "reason": "Only one site. No independent comparison.",
            }
            for r in rows
        }
        universe_count = sum(r["links"] for r in summary["states"].values()) + sum(
            r[3] for r in rows
        )
        require(
            universe_count
            == sum(
                r["price_links"]
                for x in manifest["states"].values()
                for r in x["stats"]
                if r["disclosure_level"] == "plan"
            ),
            "Direct universe mismatch",
        )
        summary["professional_fee"] = {k: metrics(v) for k, v in whole.items()}
        summary["professional_fee"]["combined"] = metrics(
            whole["same_county"] + whole["other_counties"]
        )
        summary["script_sha256"] = hashfile(Path(__file__))
        out = Path(
            tempfile.mkdtemp(
                prefix="prediction-",
                dir=data_directory(ROOT / "reports/national-coordination/integration"),
            )
        )
        target = out / "evaluation.json"
        target.write_text(json.dumps(summary, indent=2) + "\n")
        print(target, hashfile(target), summary["professional_fee"])


if __name__ == "__main__":
    main()

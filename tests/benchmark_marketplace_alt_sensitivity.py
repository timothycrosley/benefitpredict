"""Offline paired sensitivity. Historical disclosures only, no patient or plan credit."""

import hashlib
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests import benchmark_marketplace_alternative_holdout as h

OLD = h.OUT / "alternative-holdout-5kuvf7ok/summary.json"
OLD_PIN = "2d1ef55eaf3c26261371ebb273ba90d11f9fcc1b71dc446d555c0177d6b724e8"
SCORER = "a33cc0e2643ab36e892941de61ef58d39ba4f57344875bd3cccc5e719b23115a"
TERMS = h.OUT / "contract-scope-k5rn03fr"
TERMS_PIN = "50b23ee6dba0e7f4c481790b55e3ed442d88d8f899464b0bee10ac23b48fe065"
CONFIG = {
    "threads": 1,
    "memory_limit": "180MB",
    "max_temp_directory_size": "0GB",
    "preserve_insertion_order": False,
}


def components(people):
    parent = {}

    def find(token):
        parent.setdefault(token, token)
        while parent[token] != token:
            parent[token] = parent[parent[token]]
            token = parent[token]
        return token

    for _, _, provider, org, npi in people:
        if not org:
            continue
        if provider and h.normalize(provider):
            parent[find("p" + h.normalize(provider))] = find(org)
        if npi:
            parent[find("n" + npi)] = find(org)
    geo = defaultdict(set)
    for county, city, _, org, _ in people:
        if org and county:
            geo[find(org)].add(("county", county))
        if org and city:
            geo[find(org)].add(("city", h.normalize(city)))
    return {org: find(org) for _, _, _, org, _ in people if org}, geo


def locate(sha, receipt, contracts):
    # One pass per source, including when several panels reuse its contract rows.
    singles = defaultdict(set)
    digest = hashlib.sha256()
    with (h.CONTROL / (sha + ".jsonl")).open("rb") as data:
        for line in data:
            digest.update(line)
            w = json.loads(line)
            if w["status"] == "active":
                singles[tuple(w["scope"])].add((w["item"], w["rate"]))
    require(digest.hexdigest() == receipt["proof"], "Control proof drift")
    path = TERMS / (sha + ".parquet")
    require(hashfile(path) == contracts["sha"], "Contract drift")
    multi = defaultdict(set)
    with duckdb.connect(config=CONFIG) as d:
        cur = d.execute(
            """select distinct panel,code,npi,org,pos,item,rate from read_parquet(?)
                   where term_scope='unmodified'""",
            [str(path)],
        )
        while batch := cur.fetchmany(4096):
            for *scope, item, rate in batch:
                multi[tuple(scope)].add((item, rate))
    return singles, multi


def combine(donors, loc):
    # Merge components sharing even one source item/rate, ignoring price
    # ordinal, site and provider group. This can overblock common schedules.
    parent = {}

    def find(t):
        parent.setdefault(t, t)
        while parent[t] != t:
            parent[t] = parent[parent[t]]
            t = parent[t]
        return t

    for component in donors:
        for key in loc[component]:
            parent[find(key)] = find(component)
    votes = defaultdict(set)
    for c in donors:
        votes[find(c)].add(donors[c])
    return [median(v) for v in votes.values()]


def predict(votes):
    if len(votes) < 5:
        return None, False, False
    value = median(votes)
    return (
        value,
        sum(abs(v - value) <= value * 0.05 for v in votes) * 10 >= 9 * len(votes),
        max(votes) == min(votes),
    )


def paired(panel, rows, people, locators, amounts):
    base, bgeo = components([r[:5] for r in rows])
    full, fgeo = components(people)
    strata = defaultdict(set)
    for county, city, _, org, npi, role, code, pos, lo, hi, single in rows:
        strata[role, code, pos].add(
            (county, h.normalize(city), npi, org, lo, hi, single)
        )
    for key, records in strata.items():
        _, code, pos = key
        b = defaultdict(set)
        f = defaultdict(set)
        all_rates = defaultdict(set)
        donor_rates = defaultdict(set)
        for _, _, npi, org, lo, _, single in records:
            scope = (panel, code, npi, org, pos)
            rates = locators[0 if single else 1][scope]
            require(
                rates and all(None not in pair for pair in rates),
                "Missing original rate locator",
            )
            c = full[org]
            all_rates[c].update(rates)
            if single:
                b[base[org]].add(lo)
                f[c].add(lo)
                donor_rates[c].update(rates)
        baseline = {k: median(v) for k, v in b.items()}
        expanded = {k: median(v) for k, v in f.items()}
        bc = {}
        fc = {}
        for _, _, npi, org, lo, hi, single in sorted(records):
            c = base[org]
            if c not in bc:
                bc[c] = predict(
                    [
                        v
                        for k, v in baseline.items()
                        if k != c and bgeo[k].isdisjoint(bgeo[c])
                    ]
                )
            g = full[org]
            if g not in fc:
                peers = {
                    k: v
                    for k, v in expanded.items()
                    if k != g and fgeo[k].isdisjoint(fgeo[g])
                }
                clean = {
                    k: v
                    for k, v in peers.items()
                    if all_rates[g].isdisjoint(donor_rates[k])
                }
                fc[g] = (
                    predict(list(peers.values())),
                    predict(list(clean.values())),
                    predict(combine(clean, donor_rates))
                    if len(clean) >= 5
                    else (None, False, False),
                    len(clean) < len(peers),
                )
            observed = (lo,) if single else amounts[code, npi, org, pos]
            require(min(observed) == lo and max(observed) == hi, "Different scope")
            yield (key, single, lo, hi, observed, bc[c], *fc[g])


def metrics(items):
    result = {}
    for i, label in enumerate(["baseline", "expanded", "schedule", "clustered"], 5):
        predictions = [(r[0], r[1], r[2], r[3], *r[i]) for r in items]
        result[label] = h.score(predictions)
        result[label]["observed_member"] = sum(
            not r[1] and r[i][0] in r[4] for r in items
        )
        pairs = [
            r for r in items if r[1] and r[5][0] is not None and r[i][0] is not None
        ]
        result[label]["common_truth"] = {
            "count": len(pairs),
            "before_abs_cents": sum(abs(r[2] - r[5][0]) for r in pairs),
            "after_abs_cents": sum(abs(r[2] - r[i][0]) for r in pairs),
            "before_exact": sum(r[2] == r[5][0] for r in pairs),
            "after_exact": sum(r[2] == r[i][0] for r in pairs),
            "before_within_10pct": sum(abs(r[2] - r[5][0]) <= r[2] / 10 for r in pairs),
            "after_within_10pct": sum(abs(r[2] - r[i][0]) <= r[2] / 10 for r in pairs),
        }
    result["shared_rate_targets"] = [
        sum(r[1] == single and r[6][0] is not None and r[-1] for r in items)
        for single in (True, False)
    ]
    return result


def run():
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    require(hashfile(Path(h.__file__)) == SCORER, "Scorer changed")
    with reservation(3_000_000):
        old = h.checked(OLD, OLD_PIN)
        sources = h.checked(h.BASE / "summary.json", h.PIN)
        index = h.checked(h.INDEX / "report.json", h.INDEX_PIN)
        receipts = h.checked(h.CONTROL / "summary.json", h.CONTROL_PIN)
        contracts = h.checked(TERMS / "report.json", TERMS_PIN)
        require(contracts["index"] == h.INDEX_PIN, "Wrong index")
    jobs = defaultdict(list)
    for k, v in sources.items():
        if not k.startswith("TX"):
            jobs[v["source"]].append(k)
    allrows = []
    results = {}
    for sha, keys in sorted(jobs.items()):
        with reservation(0):
            locators = locate(sha, receipts[sha], contracts["sources"][sha])
            people = []
            panels = []
            for k in sorted(keys):
                require(
                    index[k]["raw"] == contracts["sources"][sha]["witness"],
                    "Wrong source witness",
                )
                with duckdb.connect(config=CONFIG) as d:
                    rows = h.panel(d, k, sources[k], receipts[sha], index[k])
                    people.extend(
                        d.execute(
                            "select distinct county,city,provider,org,npi from o"
                        ).fetchall()
                    )
                    amounts = {}
                    for *key, values in d.execute(
                        """select distinct code,npi,org,pos,raw_cents from a where status='multiple observed amounts'"""
                    ).fetchall():
                        require(
                            amounts.setdefault(tuple(key), tuple(values))
                            == tuple(values),
                            "Ambiguous rate set",
                        )
                    panels.append((k, rows, amounts))
        for k, rows, amounts in panels:
            evaluated = list(paired(k, rows, people, locators, amounts))
            report = metrics(evaluated)
            for arm, v in old["panels"][k].items():
                require(v == report["baseline"][arm], "Baseline drift " + k)
            results[k] = report
            allrows.extend(evaluated)
        del panels, people, locators
    overall = metrics(allrows)
    require(
        results.keys() == old["panels"].keys()
        and all(overall["baseline"][k] == v for k, v in old["summary"].items()),
        "Baseline totals drift",
    )
    report = {
        "summary": overall,
        "panels": results,
        "pins": [OLD_PIN, SCORER, TERMS_PIN, h.PIN, h.INDEX_PIN, h.CONTROL_PIN],
        "scope": "Historical disclosure sensitivity only. No site, claims, participation, or plan credit. All 25 non-TX panels. Each scored observation remains in the same panel, role, code and POS. Full graph uses all valid identity fields in every observation ledger sharing a source even before amount or role filtering. Same county or normalized city in any connected component excludes donor. Schedule additionally excludes every donor component sharing a source item/rate record with any assessed member of the target component within that stratum. Clustered additionally requires five disjoint source item/rate clusters, each voting once with the median of distinct donor medians. Each model requires at least five votes. Multi observed_member records exact membership, not accuracy. Counts are panel observations, not independent samples. shared_rate_targets ordered single then multiple, among expanded predictions.",
        "credit": 0,
    }
    with reservation(3_000_000):
        path = (
            Path(
                tempfile.mkdtemp(
                    prefix="alternative-sensitivity-", dir=data_directory(h.OUT)
                )
            )
            / "summary.json"
        )
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(path, hashfile(path), flush=True)
        for k, v in overall.items():
            print(
                k,
                (v["all"], v["common_truth"], v["observed_member"])
                if isinstance(v, dict)
                else v,
            )


if __name__ == "__main__":
    run()

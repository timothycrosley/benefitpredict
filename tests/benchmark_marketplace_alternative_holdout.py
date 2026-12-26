"""Test historical professional rate prediction. No plan or patient attribution."""

import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median

import duckdb

from scripts.marketplace_alternative_coverage import INDEX
from scripts.marketplace_alternative_coverage import PIN as INDEX_PIN
from scripts.marketplace_alternative_index import (
    BASE,
    CONFIG,
    OUT,
    PIN,
    checked,
    data_directory,
    hashfile,
    require,
    reservation,
    wa,
)

CONTROL = OUT / "singleton-controls-uilhl9d8"
CONTROL_PIN = "4c7142dc4af92b8504d599bc4ea2bd6d01b37e1a29bbfbfc29f336e778561445"


def normalize(s):
    return re.sub(r"[^A-Z0-9]+", "", s.upper())


def panel(d, key, source, proof, index):
    require(
        index["source"] == source["source"] and index["network"] == source["network"],
        "Different route",
    )
    p = BASE / (key + "-observations.parquet")
    require(hashfile(p) == source["files"][p.name], "Ledger drift")
    control = CONTROL / (key + ".json")
    require(hashfile(control) == proof["panels"][key]["sha"], "Replay drift")
    alt = INDEX / (key + ".parquet")
    require(hashfile(alt) == index["sha"], "Peer drift")
    d.read_parquet(str(p)).create_view("o")
    d.read_parquet(str(alt)).create_view("a")
    d.execute(
        """create table verified as select * from read_json(?,format='array',
        columns={org:'VARCHAR',npi:'VARCHAR',pos:'VARCHAR',code:'VARCHAR',cents:'BIGINT',raw_scope:'VARCHAR'})
        where raw_scope='unique'""",
        [str(control)],
    )
    rows = d.execute("""select distinct county,city,provider,org,npi,role,code,pos,cents,cents,true
      from o semi join verified using(org,npi,code,pos,cents)
      where displayable
      union all
      select distinct county,city,provider,org,npi,role,code,pos,list_min(raw_cents),list_max(raw_cents),false
      from a where status='multiple observed amounts' and role_place and snapshot is not null
      and review!='expanded or new plan' order by all""").fetchall()
    rules = {
        (c, r, p)
        for c in {row[6] for row in rows}
        for r, m, places in wa.rules("CPT" if c.isdigit() else "HCPCS", c)
        if not m
        for p in places
    }
    return [row for row in rows if (row[6], row[5], row[7]) in rules and all(row[:5])]


def evaluate(rows):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for _, _, provider, org, npi, *_ in rows:
        for token in ["p" + normalize(provider), "n" + npi]:
            parent[find(token)] = find(org)
    geo = defaultdict(set)
    groups = defaultdict(set)
    for county, city, _, org, npi, role, code, pos, low, high, single in rows:
        geo[find(org)].update([("county", county), ("city", normalize(city))])
        groups[role, code, pos].add(
            (county, normalize(city), find(org), npi, org, low, high, single)
        )
    for key, g in groups.items():
        # A single vote per independent donor component. Keep whole components
        # out when any of their observations shares the target city or county.
        values = defaultdict(set)
        for county, city, component, _, _, lo, hi, single in sorted(g):
            if single:
                values[component].add(lo)
        donors = {k: median(v) for k, v in values.items()}
        for county, city, component, _, _, lo, hi, single in sorted(g):
            peers = [
                v
                for k, v in donors.items()
                if k != component and geo[k].isdisjoint(geo[component])
            ]
            point = median(peers) if len(peers) >= 5 else None
            close = sum(abs(v - point) <= point * 0.05 for v in peers) if point else 0
            yield (
                key,
                single,
                lo,
                hi,
                point,
                bool(point and close * 10 >= 9 * len(peers)),
                bool(point and max(peers) == min(peers)),
            )


def metrics(rows):
    truth = [(lo, p) for _, single, lo, _, p in rows if single and p is not None]
    alternatives = [
        (lo, hi, p) for _, single, lo, hi, p in rows if not single and p is not None
    ]
    errors = [abs(lo - p) for lo, p in truth]
    return {
        "single": sum(s for _, s, *_ in rows),
        "predicted_single": len(truth),
        "exact": errors.count(0),
        "within_10pct": sum(abs(lo - p) <= lo / 10 for lo, p in truth),
        "mae_usd": sum(errors) / len(errors) / 100 if errors else None,
        "multi": sum(not s for _, s, *_ in rows),
        "predicted_multi": len(alternatives),
        "within_observed_bounds": sum(lo <= p <= hi for lo, hi, p in alternatives),
    }


def score(rows):
    return {
        name: metrics(
            [
                (
                    key,
                    s,
                    lo,
                    hi,
                    p
                    if mode == 0 or (mode == 1 and close) or (mode == 2 and unanimous)
                    else None,
                )
                for key, s, lo, hi, p, close, unanimous in rows
            ]
        )
        for mode, name in enumerate(["all", "90pct_within_5pct", "unanimous"])
    }


def main():
    sources = checked(BASE / "summary.json", PIN)
    index = checked(INDEX / "report.json", INDEX_PIN)
    receipts = checked(CONTROL / "summary.json", CONTROL_PIN)
    all_rows = []
    panels = {}
    for k, meta in sorted(sources.items()):
        if k.startswith("TX"):
            continue
        with duckdb.connect(config=CONFIG) as d:
            rows = list(evaluate(panel(d, k, meta, receipts[meta["source"]], index[k])))
        panels[k] = score(rows)
        all_rows.extend(rows)
    summary = score(all_rows)
    with reservation(1000000):
        out = Path(
            tempfile.mkdtemp(prefix="alternative-holdout-", dir=data_directory(OUT))
        )
        report = {
            "source": PIN,
            "index": INDEX_PIN,
            "controls": CONTROL_PIN,
            "panels": panels,
            "summary": summary,
            "by_code": {
                c: score([r for r in all_rows if r[0][1] == c])
                for c in sorted({r[0][1] for r in all_rows})
            },
            "scope": "Historical negotiated amounts only. Exclude TX. Bounds agreement on ambiguous rows is not accuracy. No plan or patient credit.",
        }
        (out / "summary.json").write_text(json.dumps(report, indent=2))
        print(out, summary, hashfile(out / "summary.json"))


if __name__ == "__main__":
    main()

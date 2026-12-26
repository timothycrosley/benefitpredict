"""Offline service presence regression. Run python -m tests.benchmark_additive_coverage.

Every 2027 production and additional listing gets a reversible 256-bit mask per
source, preserving the original county, plan, and code units. This complements
byte parity and lookup tests. It does not establish current participation.
"""

import csv
import gzip
import json
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from scripts.additive_prices import CFG, STAGE, checked
from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import data_directory, reservation
from tests import benchmark_marketplace_production as prod

CAT = STAGE / "additive-catalog-rim3gx68"
PRICES = STAGE / "additive-prices-88wu_ocb"
CAT_SHA = "10c0ac672fc5075f3dfba5d64302ebccc1c6e5b84b1279dadf94f5a2bb7ae336"
PRICE_SHA = "72bec45b58cbead6d14518783e24f7d0c27fe8b4de39b4962a6fe81731f39c25"


def read_sidecars(db, old):
    cat = json.loads(checked(CAT / "manifest.json", CAT_SHA).read_bytes())
    price = json.loads(checked(PRICES / "manifest.json", PRICE_SHA).read_bytes())
    require(cat["bundle"] == prod.WEB, "Catalog parent")
    extra = set()
    for st, entry in cat["states"].items():
        f = entry["parquet"]
        db.read_parquet(checked(CAT / f, cat["files"][f])).create_view(
            "more", replace=True
        )
        keys = db.execute(
            "select state,county,plan_id from more where year=2027 and state=?", [st]
        ).fetchall()
        require(len(keys) == len(set(keys)) == entry["listings"], "Catalog drift " + st)
        extra.update(keys)
    require(not extra.intersection(old), "Overwritten listing")
    added = {}
    unsupported = Counter()
    for st, entry in price["states"].items():
        f = entry["parquet"]
        db.read_parquet(checked(PRICES / f, price["files"][f])).create_view(
            "rates", replace=True
        )
        rows = db.execute(
            """select state,county,plan_id,disclosure_level,
          bitstring_agg(idx,1,256)::varchar bits,count(distinct code),count(*),
          countif(idx is null or year is distinct from 2027 or state is distinct from ?)
          from rates left join codes using(code) group by all""",
            [st],
        ).fetchall()
        require(sum(r[6] for r in rows) == entry["rows"], "Missing observations")
        for state, county, plan, level, bits, n, _, bad in rows:
            require(level in ("product", "plan"), "Unknown scope")
            key = state, county, plan
            mask = int(bits or "0", 2)
            require(n == mask.bit_count() and bad == 0, "Unsupported code or scope")
            added.setdefault(key, {})[level] = mask
            if key not in old and key not in extra:
                unsupported[(st, plan[:5], level)] += n
    return extra, added, price["totals"], unsupported


def counts(left, direct, inferred):
    combined = direct | inferred
    right = left | combined
    return {
        "listings": 1,
        "before_priced": int(bool(left)),
        "after_priced": int(bool(right)),
        "first": int(not left and bool(right)),
        "last": int(left and not right),
        "before": left.bit_count(),
        "after": right.bit_count(),
        "preserved": (left & right).bit_count(),
        "lost": (left & ~right).bit_count(),
        "direct": direct.bit_count(),
        "inferred": inferred.bit_count(),
        "scope_overlap": (direct & inferred).bit_count(),
        "gross_unique": combined.bit_count(),
        "overlap": (left & combined).bit_count(),
        "direct_overlap": (left & direct).bit_count(),
        "inferred_overlap": (left & inferred).bit_count(),
        "new": (combined & ~left).bit_count(),
        "new_direct": (direct & ~left).bit_count(),
        "new_inferred_only": (inferred & ~(left | direct)).bit_count(),
        "new_direct_listings": int(bool(direct & ~left)),
        "first_direct": int(not left and bool(direct)),
    }


def inventory(rows, universe):
    c = Counter()
    plans = set()
    before = set()
    after = set()
    for key in universe:
        st, _, plan = key
        plans.add((st, plan))
        a, b, d = rows[key]
        c.update(counts(a, b, d))
        if a:
            before.add((st, plan))
        if a | b | d:
            after.add((st, plan))
    c.update(
        plans=len(plans),
        before_priced_plans=len(before),
        after_priced_plans=len(after),
        possible_units=len(universe) * 256,
    )
    require(
        c["lost"] == c["last"] == 0
        and c["before"] + c["new"] == c["after"]
        and c["new_direct"] + c["new_inferred_only"] == c["new"]
        and before <= after,
        "Presence regression",
    )
    return c


def build(db, out):
    states = prod.catalog(db)
    release, (old, rescored), _ = prod.old(db)
    require("WA" in states and any(k[0] == "WA" for k in old), "Missing WA")
    extra, added, totals, unsupported = read_sidecars(db, old)
    codes = [r[0] for r in db.execute("select code from codes order by idx").fetchall()]
    require(len(codes) == len(set(codes)) == 256, "Basket changed")
    rows = {}
    by_state = defaultdict(dict)
    by_issuer = defaultdict(Counter)
    path = out / "listings.csv.gz"
    with gzip.open(path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "state",
                "county",
                "plan_id",
                "inventory",
                "frozen",
                "rescored",
                "direct",
                "inferred",
                "union",
            ]
        )
        for k in sorted(old.keys() | extra):
            st, county, plan = k
            left = old.get(k, (0, None))[0]
            late = rescored.get(k, (0, None))[0]
            a = added.get(k, {})
            direct, inferred = a.get("plan", 0), a.get("product", 0)
            rows[k] = left, direct, inferred
            masks = [left, late, direct, inferred, left | direct | inferred]
            scope = "added" if k in extra else "original"
            w.writerow([st, county, plan, scope, *[f"{i:064x}" for i in masks]])
            c = counts(*rows[k])
            by_state[st].setdefault(scope, Counter()).update(c)
            if k in extra and a:
                by_issuer[st + ":" + plan[:5]].update(c)
    original = inventory(rows, old)
    expanded = inventory(rows, rows)
    new = inventory(rows, extra)
    require(len(rows) == release["listings"] + len(extra), "Catalog union drift")
    for field, entry in (("direct", "plan_services"), ("inferred", "product_services")):
        level = "plan" if field == "direct" else "product"
        require(
            expanded[field]
            + sum(n for (_, _, lvl), n in unsupported.items() if level == lvl)
            == totals[entry],
            "Price denominator drift",
        )
    return {
        "year": 2027,
        "commit": prod.COMMIT,
        "bundle": prod.WEB,
        "hf": prod.HF,
        "inputs": {CAT.name: CAT_SHA, PRICES.name: PRICE_SHA, **prod.SCORES},
        "states": sorted({k[0] for k in rows}),
        "production_all_code_inventory": release,
        "baseline_sensitivity": prod.delta(old, rescored)["total"],
        "ledger": {
            "file": path.name,
            "sha256": hashfile(path),
            "rows": len(rows),
            "encoding": "64 hexadecimal digits per service mask. Most significant bit is first code.",
            "codes": codes,
        },
        "original": original,
        "expanded": expanded,
        "added_listings": new,
        "by_state": by_state,
        "priced_added_by_issuer": by_issuer,
        "orphan_services": sum(unsupported.values()),
        "orphan_by_scope": {":".join(k): v for k, v in unsupported.items()},
        "off_basket_observations": 0,
        "limits": [
            "Units are unique 2027 state, county FIPS, plan ID, basket code keys. Overlap does not imply equal amounts.",
            "Before uses frozen production service presence. Expanded before adds the new listings with no prior services.",
            "After is a union over immutable production and qualified sidecars. Verify production byte and lookup parity separately.",
            "Direct and inferred refer to the added evidence only. Amounts are dated, not current participation or patient costs.",
            "Possible units use all 256 codes per listing without applicability screening.",
        ],
    }


if __name__ == "__main__":
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    with reservation(100_000_000), duckdb.connect(config=CFG) as db:
        out = Path(
            tempfile.mkdtemp(
                prefix="additive-coverage-",
                dir=data_directory(prod.REPORTS / "national-coordination/integration"),
            )
        )
        report = build(db, out)
        f = out / "report.json"
        f.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
        print(f, hashfile(f))
        for k in ("original", "expanded", "added_listings", "orphan_services"):
            print(k, report[k])
        require(report["orphan_services"] == 0, "Review orphan prices")

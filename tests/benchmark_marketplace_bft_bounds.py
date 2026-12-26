"""Diagnostic bounds from compact BFT practice keys. No price attribution."""

import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import duckdb

from scripts.national_release import hashfile
from scripts.national_verify import require
from scripts.wa_storage import ROOT, data_directory, reservation
from tests import benchmark_marketplace_bft_parity as prior

SOURCE = ROOT / "reports/national-coordination/integration/bft-primary-hyqw4nwf"
PIN = "e869595ed76a28c0d6cd195785c5744b93a0fde9c266c5b275d31033065e947e"


def bounds(cents, values):
    if not values:
        return None
    lo, hi = values[0], values[-1]
    require(
        values == sorted(set(values)) and lo > 0 and cents not in values,
        "Invalid options",
    )
    values_below = [v for v in values if v < cents]
    values_above = [v for v in values if v > cents]
    left = max(values_below, default=None)
    right = min(values_above, default=None)
    paired = left is not None and right is not None
    return {
        "values_cents": values,
        "min_cents": lo,
        "max_cents": hi,
        "width_cents": hi - lo,
        "width_pct_of_min": round(100 * (hi - lo) / lo, 3),
        "narrow_10pct": hi * 10 <= lo * 11,
        "brackets": paired,
        "nearest_lower": left,
        "nearest_upper": right,
        "nearest_difference_cents": min(abs(v - cents) for v in values),
        "adjacent_gap_cents": right - left if paired else None,
        "adjacent_midpoint_exact": paired and left + right == 2 * cents,
        "adjacent_midpoint_half_up": paired and (left + right + 1) // 2 == cents,
        "any_midpoint_half_up": any(
            2 * cents - v in values_above or 2 * cents - v - 1 in values_above
            for v in values_below
        ),
    }


def summarize(rows, key):
    selected = [r for r in rows if r[key] and r[key]["brackets"]]

    def distribution(field, scale=100):
        series = sorted(r[key][field] for r in selected)
        return {
            "min": series[0] / scale,
            "median": median(series) / scale,
            "p90": series[(9 * len(series) - 1) // 10] / scale,
            "max": series[-1] / scale,
        }

    return {
        "practices": len(selected),
        "links": sum(r["multiplicity"] for r in selected),
        "counties": len({r["county"] for r in selected}),
        "count_by_options": Counter(len(r[key]["values_cents"]) for r in selected),
        "width_usd": distribution("width_cents"),
        "spread_pct_min": distribution("width_pct_of_min", 1),
        "adjacent_gap_usd": distribution("adjacent_gap_cents"),
        "nearest_difference_usd": distribution("nearest_difference_cents"),
        **{
            field: sum(r[key][field] for r in selected)
            for field in (
                "narrow_10pct",
                "adjacent_midpoint_exact",
                "adjacent_midpoint_half_up",
                "any_midpoint_half_up",
            )
        },
        "two_options_midpoint_half_up": sum(
            len(r[key]["values_cents"]) == 2 and r[key]["adjacent_midpoint_half_up"]
            for r in selected
        ),
        "narrow_links": sum(
            r["multiplicity"] for r in selected if r[key]["narrow_10pct"]
        ),
    }


def build(d):
    path = SOURCE / "report.json"
    require(hashfile(path) == PIN, "Parent review drift")
    r = json.loads(path.read_bytes())
    file = SOURCE / "missing.parquet"
    require(
        hashfile(file) == r["missing_sha"]
        and hashfile(Path(prior.__file__)) == r["script"]
        and r["source"] == prior.SHA,
        "Input drift",
    )
    info = prior.bc.META / "BFT-evidence.json"
    plans = prior.bc.META / "BFT-catalog.parquet"
    require(
        hashfile(info) == prior.bc.PANELS_SHA["BFT"]
        and hashfile(plans) == json.loads(info.read_bytes())["files"][plans.name],
        "Plan footprint drift",
    )
    d.read_parquet(str(file)).create_view("g")
    d.read_parquet(str(plans)).create_view("catalog")
    src = d.execute(
        """select county,provider_id,cents,all_amounts,local_options,mult from g
        join (select county,count(distinct plan_id) mult from catalog where network=? group by county) using(county)
        where code='99213' and role='primary' and blocker='median absent from active POS11 bill amounts'
        order by county,provider_id""",
        [prior.NET],
    ).fetchall()
    require(
        len(src) == len({a[:2] for a in src}) == 887
        and sum(a[-1] for a in src) == 6092,
        "Unresolved population",
    )
    rows = []
    for county, pid, cents, all_values, local, mult in src:
        require(set(local or []) <= set(all_values), "Unexpected local amount")
        bill = bounds(cents, all_values)
        if not bill["brackets"]:
            require(cents > max(all_values), "Unexpected below-range cohort")
            continue
        regional = bounds(cents, local)
        if not regional:
            scope = "billing only"
        elif not regional["brackets"]:
            scope = "one local option"
        elif regional["values_cents"] == all_values:
            scope = "all options locally supported"
        elif local[0] == all_values[0] and local[-1] == all_values[-1]:
            scope = "same endpoints, different option set"
        else:
            scope = "local endpoints narrower"
        rows.append(
            {
                "county": county,
                "provider_id": pid,
                "code": "99213",
                "role": "primary",
                "production_cents": cents,
                "multiplicity": mult,
                "billing": bill,
                "regional": regional,
                "scope": scope,
                "provider_applicable": False,
                "patient_estimate": False,
            }
        )
    require(len(rows) == 876, "Bracket denominator")
    return rows


def main():
    with (
        reservation(3_000_000) as root,
        duckdb.connect(
            config={"threads": 1, "memory_limit": "64MB", "temp_directory": ""}
        ) as d,
    ):
        rows = build(d)
        paths = defaultdict(list)
        for r in rows:
            paths[r["scope"]].append(r)
        folder = Path(
            tempfile.mkdtemp(
                prefix="bft-bounds-",
                dir=data_directory(root / "reports/national-coordination/integration"),
            )
        )
        data = folder / "practices.jsonl"
        with data.open("x") as sink:
            for r in rows:
                sink.write(json.dumps(r, separators=(",", ":")) + "\n")
        summary = {
            "private": True,
            "credit": 0,
            "parent": PIN,
            "source": prior.SHA,
            "network": prior.NET,
            "script": hashfile(Path(__file__)),
            "rows_sha": hashfile(data),
            "scope": "2026-11-16 BFT, historical unmodified 99213 POS 11 professional negotiated FFS outpatient terms. 876 county/practice keys within biller bounds, 11 above the maximum omitted. All 876 join by reconstructed billing identifier. No display-only join.",
            "billing_scope": "All same-biller active observations, including groups with unresolved term quality and locations outside the county. Diagnostic only.",
            "regional_scope": "Same biller, registry county and primary-care individual with complete applicable term. Endpoints may be different clinicians. Missing site, common NPI, enrollment, competing biller and appointment corroboration. No applicability at a provider, practice, plan or visit. No interpolation.",
            "weighting": "One vote per county/provider_id. Link counts reflect catalog multiplicity only. Dollar quantiles use median and nearest-rank p90. Narrow means maximum <= 110% of minimum. Half-up midpoint describes arithmetic consistency only. No raw support for the median itself.",
            "provider_confirmed": 0,
            "by_scope": {
                k: {"practices": len(v), "links": sum(r["multiplicity"] for r in v)}
                for k, v in paths.items()
            },
            "bill_brackets": summarize(rows, "billing"),
            "regional_brackets": summarize(rows, "regional"),
        }
        report = folder / "report.json"
        report.write_text(json.dumps(summary, indent=2))
        print(report, hashfile(report), summary)


if __name__ == "__main__":
    main()
